"""Gold tracker collection and snapshot artifact builder (CLI only)."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from domains.trackers.analysis.correlations import build_gold_correlations
from domains.trackers.analysis.regression import (
    build_four_axis_gold_regression,
    build_legacy_gold_regression,
)
from domains.trackers.analysis.score_history import (
    append_score_snapshot,
    build_gold_references,
    load_json_if_exists,
)
from domains.trackers.analysis.scoring import (
    build_composite_score,
    compute_liquidity_signals,
    positive_streak,
)
from domains.trackers.collectors.providers import (
    fetch_cftc_cot,
    fetch_fred,
    fetch_gold_history,
    fetch_gold_spot,
    read_wgc_workbooks,
    sanitize_error,
)

COLUMNS = [
    "date",
    "gold_price",
    "gold_20d_pct",
    "real_yield_10y",
    "real_yield_20d_change_bp",
    "dollar_index",
    "dollar_20d_pct",
    "vix",
    "vix_20d_pct",
    "real_yield_z",
    "dollar_z",
    "vix_z",
    "gold_macro_score",
]
CONTEXT_SERIES = {
    "treasury_10y": "DGS10",
    "breakeven_10y": "T10YIE",
    "term_premium_10y": "THREEFYTP10",
    "pce_index": "PCEPI",
    "core_pce_index": "PCEPILFE",
    "nasdaq_100": "NASDAQ100",
    "hy_spread": "BAMLH0A0HYM2",
    "interest_gdp_pct": "FYOIGDA188S",
    "debt_gdp_pct": "GFDEGDQ188S",
}
SERIES_UNITS = {
    "gold_price": "USD/oz",
    "real_yield_10y": "%",
    "dollar_index": "지수",
    "vix": "지수",
    "treasury_10y": "%",
    "breakeven_10y": "%",
    "term_premium_10y": "%",
    "pce_index": "지수",
    "core_pce_index": "지수",
    "nasdaq_100": "지수",
    "hy_spread": "%",
    "cftc_managed_money_net": "계약",
    "interest_gdp_pct": "%",
    "debt_gdp_pct": "%",
    "etf_flow_usd_mn": "백만 USD",
    "central_bank_net_tonnes": "톤",
}


def _align_asof(source: pd.Series, dates: pd.DatetimeIndex, max_age_days: int = 10) -> pd.Series:
    source = source.dropna().sort_index()
    union = source.index.union(dates)
    aligned = source.reindex(union).sort_index().ffill().reindex(dates)
    observed = pd.Series(source.index, index=source.index).reindex(union).sort_index().ffill().reindex(dates)
    age = pd.Series(dates, index=dates) - observed
    return aligned.where(age <= pd.Timedelta(days=max_age_days))


def build_daily_dataset(series: dict[str, pd.Series], rolling_window: int = 252) -> pd.DataFrame:
    if rolling_window < 2:
        raise ValueError("rolling_window must be at least 2")
    gold = series["gold_price"].dropna().sort_index()
    dates = gold.index[gold.index.weekday < 5]
    if dates.has_duplicates:
        raise ValueError("gold dates must be unique")
    frame = pd.DataFrame(index=dates)
    frame["gold_price"] = gold.reindex(dates)
    for name in ("real_yield_10y", "dollar_index", "vix"):
        frame[name] = _align_asof(series[name], dates)
    frame["gold_20d_pct"] = frame["gold_price"] / frame["gold_price"].shift(20) - 1
    frame["real_yield_20d_change_bp"] = (frame["real_yield_10y"] - frame["real_yield_10y"].shift(20)) * 100
    frame["dollar_20d_pct"] = frame["dollar_index"] / frame["dollar_index"].shift(20) - 1
    frame["vix_20d_pct"] = frame["vix"] / frame["vix"].shift(20) - 1
    for value, z in (("real_yield_20d_change_bp", "real_yield_z"), ("dollar_20d_pct", "dollar_z"), ("vix_20d_pct", "vix_z")):
        history = frame[value].rolling(rolling_window, min_periods=rolling_window)
        std = history.std()
        frame[z] = ((frame[value] - history.mean()) / std).where(std > 0)
    frame["gold_macro_score"] = -0.50 * frame["real_yield_z"] - 0.35 * frame["dollar_z"] + 0.15 * frame["vix_z"]
    frame.insert(0, "date", frame.index.strftime("%Y-%m-%d"))
    return frame[COLUMNS].reset_index(drop=True)


def build_context(inputs: dict[str, pd.Series], monthly: pd.DataFrame) -> dict[str, Any]:
    result: dict[str, Any] = {"market": {}, "fiscal": {}, "demand": {}, "pressure": None}
    market_keys = ("treasury_10y", "breakeven_10y", "term_premium_10y", "pce_index", "core_pce_index", "nasdaq_100", "hy_spread")
    for name, series in inputs.items():
        clean = series.dropna().sort_index()
        if not clean.empty:
            group = "demand" if name == "cftc_managed_money_net" else "market" if name in market_keys else "fiscal"
            result[group][name] = {
                "value": float(clean.iloc[-1]),
                "date": clean.index[-1].date().isoformat(),
                "previous": float(clean.iloc[-2]) if len(clean) > 1 else None,
            }
    if not monthly.empty:
        for key in ("etf_flow_usd_mn", "central_bank_net_tonnes"):
            values = monthly.dropna(subset=[key]).sort_values("month")
            if not values.empty:
                latest = values.iloc[-1]
                result["demand"][key] = {
                    "value": float(latest[key]),
                    "month": str(latest["month"]),
                    "positive_streak": positive_streak(list(zip(values["month"], values[key]))),
                }
    result["signals"] = compute_liquidity_signals(inputs)
    market, fiscal = result["market"], result["fiscal"]
    flags = []
    for group, key in ((market, "breakeven_10y"), (market, "term_premium_10y"), (fiscal, "interest_gdp_pct"), (fiscal, "debt_gdp_pct")):
        item = group.get(key)
        if item and item["previous"] is not None:
            flags.append(item["value"] > item["previous"])
    if len(flags) >= 3:
        result["pressure"] = {
            "rising": sum(flags),
            "observed": len(flags),
            "label": "상승" if sum(flags) >= 3 else "하락" if sum(flags) == 0 else "혼재",
        }
    return result


def build_trends(daily: dict[str, pd.Series], context_inputs: dict[str, pd.Series], monthly: pd.DataFrame) -> dict[str, Any]:
    trends: dict[str, Any] = {}
    for key, series in {**daily, **context_inputs}.items():
        clean = series.dropna().sort_index()
        if len(clean) < 2:
            continue
        current_date = clean.index[-1]
        if key in ("interest_gdp_pct", "debt_gdp_pct"):
            cadence = "YoY" if key == "interest_gdp_pct" else "QoQ"
            period = "Y" if cadence == "YoY" else "Q"
            base_date = clean.index[-2]
            if pd.Period(current_date, freq=period).ordinal - pd.Period(base_date, freq=period).ordinal != 1:
                continue
            unit, change = "pp", float(clean.iloc[-1] - clean.iloc[-2])
        elif key in ("pce_index", "core_pce_index"):
            cadence = "MoM"
            base_date = clean.index[-2]
            if pd.Period(current_date, freq="M").ordinal - pd.Period(base_date, freq="M").ordinal != 1:
                continue
            prior = float(clean.iloc[-2])
            if prior == 0:
                continue
            unit, change = "%", (float(clean.iloc[-1]) / prior - 1) * 100
        else:
            cadence = "WoW"
            anchor = current_date - pd.Timedelta(days=7)
            candidates = clean.loc[clean.index <= anchor]
            if candidates.empty or anchor - candidates.index[-1] > pd.Timedelta(days=5):
                continue
            base_date = candidates.index[-1]
            prior, current = float(candidates.iloc[-1]), float(clean.iloc[-1])
            if key in ("real_yield_10y", "treasury_10y", "breakeven_10y", "term_premium_10y", "hy_spread"):
                unit, change = "bp", (current - prior) * 100
            elif key == "cftc_managed_money_net":
                unit, change = "계약", current - prior
            else:
                if prior == 0:
                    continue
                unit, change = "%", (current / prior - 1) * 100
        trends[key] = {
            "cadence": cadence,
            "change": round(change, 4),
            "unit": unit,
            "base_date": base_date.date().isoformat(),
            "current_date": current_date.date().isoformat(),
        }
    for key, unit in (("etf_flow_usd_mn", "백만 USD"), ("central_bank_net_tonnes", "t")):
        if monthly.empty:
            continue
        values = monthly.dropna(subset=[key]).sort_values("month")
        if len(values) < 2:
            continue
        current, previous = values.iloc[-1], values.iloc[-2]
        if pd.Period(str(current["month"]), freq="M").ordinal - pd.Period(str(previous["month"]), freq="M").ordinal != 1:
            continue
        trends[key] = {
            "cadence": "MoM",
            "change": round(float(current[key] - previous[key]), 4),
            "unit": unit,
            "base_date": str(previous["month"]),
            "current_date": str(current["month"]),
        }
    return trends


def build_series_history(
    daily: dict[str, pd.Series],
    context_inputs: dict[str, pd.Series],
    monthly: pd.DataFrame,
    source_names: dict[str, str],
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, series in {**daily, **context_inputs}.items():
        clean = series.dropna().sort_index()
        if clean.empty:
            continue
        frequency = (
            "연간"
            if key == "interest_gdp_pct"
            else "분기"
            if key == "debt_gdp_pct"
            else "월간"
            if key in ("pce_index", "core_pce_index")
            else "주간"
            if key == "cftc_managed_money_net"
            else "일간"
        )
        result[key] = {
            "unit": SERIES_UNITS[key],
            "frequency": frequency,
            "source": source_names.get(key, key),
            "points": [{"time": observed.date().isoformat(), "value": float(value)} for observed, value in clean.items()],
        }
    if not monthly.empty:
        for key in ("etf_flow_usd_mn", "central_bank_net_tonnes"):
            values = monthly.dropna(subset=[key]).sort_values("month")
            if not values.empty:
                result[key] = {
                    "unit": SERIES_UNITS[key],
                    "frequency": "월간",
                    "source": source_names.get(key, key),
                    "points": [{"time": f"{row['month']}-01", "value": float(row[key])} for _, row in values.iterrows()],
                }
    return result


def read_monthly_demand(path: Path) -> pd.DataFrame:
    columns = ["month", "etf_flow_usd_mn", "central_bank_net_tonnes"]
    if not path.exists():
        return pd.DataFrame(columns=columns)
    frame = pd.read_csv(path, dtype={"month": str})
    if list(frame.columns) != columns:
        raise RuntimeError(f"{path.name} requires columns: {', '.join(columns)}")
    dates = pd.to_datetime(frame["month"] + "-01", format="%Y-%m-%d", errors="raise")
    if not (dates.dt.strftime("%Y-%m") == frame["month"]).all():
        raise RuntimeError(f"{path.name} month must be YYYY-MM")
    if dates.duplicated().any():
        raise RuntimeError(f"{path.name} has duplicate months")
    for key in columns[1:]:
        frame[key] = pd.to_numeric(frame[key], errors="coerce")
    return frame


def collect_gold_workspace(
    work_dir: Path,
    *,
    download_dir: Path | None = None,
    years: int = 3,
    end: date | None = None,
    api_key: str | None = None,
) -> dict[str, Any]:
    """Collect fresh gold data into work_dir/gold/data without touching published snapshots."""
    end_date = end or date.today()
    start_date = end_date - timedelta(days=round(years * 365.25))
    key = api_key if api_key is not None else (os.getenv("FRED_API_KEY") or None)
    secrets = (key,) if key else ()

    inputs = {
        "gold_price": fetch_gold_history(start_date, end_date),
        "real_yield_10y": fetch_fred("DFII10", start_date, end_date, key),
        "dollar_index": fetch_fred("DTWEXBGS", start_date, end_date, key),
        "vix": fetch_fred("VIXCLS", start_date, end_date, key),
    }
    frame = build_daily_dataset(inputs)
    latest_complete = frame.dropna(subset=["gold_macro_score"])
    if latest_complete.empty:
        raise RuntimeError("No complete gold score; widen date range or verify providers")

    data_dir = work_dir / "gold" / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    context_inputs: dict[str, pd.Series] = {}
    context_errors: dict[str, str] = {}
    for name, series_id in CONTEXT_SERIES.items():
        try:
            context_inputs[name] = fetch_fred(series_id, start_date - timedelta(days=round(15 * 365.25)), end_date, key)
        except (RuntimeError, ValueError, KeyError, TypeError, OSError) as exc:
            context_errors[name] = sanitize_error(exc, secrets)
    try:
        context_inputs["cftc_managed_money_net"] = fetch_cftc_cot(start_date - timedelta(days=round(5 * 365.25)), end_date)
    except (RuntimeError, ValueError, KeyError, TypeError, OSError) as exc:
        context_errors["cftc_managed_money_net"] = sanitize_error(exc, secrets)

    demand = read_wgc_workbooks(download_dir or (work_dir / "gold" / "download"))
    manual = read_monthly_demand(data_dir / "gold_demand_monthly.csv")
    if not manual.empty:
        demand = manual.set_index("month").combine_first(demand.set_index("month")).reset_index().sort_values("month")
    demand = demand.loc[demand["month"] <= end_date.strftime("%Y-%m")]

    source_names = {
        "gold_price": "XAUS daily XAU/USD",
        "real_yield_10y": "FRED DFII10",
        "dollar_index": "FRED DTWEXBGS",
        "vix": "FRED VIXCLS",
        **{name: f"FRED {series_id}" for name, series_id in CONTEXT_SERIES.items()},
        "cftc_managed_money_net": "CFTC Disaggregated COT (COMEX Gold 088691)",
        "etf_flow_usd_mn": "WGC Gold ETF Flows (user supplied)",
        "central_bank_net_tonnes": "WGC reported central-bank changes (user supplied)",
    }

    context = build_context(context_inputs, demand)
    provenance_path = data_dir / "gold_demand_sources.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8")) if provenance_path.is_file() else {}
    for demand_key, item in context["demand"].items():
        month_key = item.get("month")
        source = provenance.get(demand_key, {}).get(month_key) if month_key else None
        if source:
            item["provenance"] = source
    context["trends"] = build_trends(inputs, context_inputs, demand)
    history = build_series_history(inputs, context_inputs, demand, source_names)
    context["composite"] = build_composite_score(latest_complete.iloc[-1], context)
    latest_row = latest_complete.iloc[-1]
    latest_payload = {
        col: (latest_row[col] if col == "date" else float(latest_row[col]))
        for col in COLUMNS
        if col not in ("real_yield_z", "dollar_z", "vix_z")
    }
    latest_payload["legacy_macro_score"] = latest_payload["gold_macro_score"]
    latest_payload["gold_macro_score"] = context["composite"]["score"]
    latest_payload["signal"] = context["composite"]["signal"]
    generated_at = datetime.now(UTC).isoformat()
    context["errors"] = context_errors
    context["source_names"] = source_names
    context["generated_at"] = generated_at
    context["as_of"] = end_date.isoformat()

    spot = fetch_gold_spot()
    metadata = {
        "generated_at": generated_at,
        "source_dates": {name: ser.index.max().date().isoformat() for name, ser in inputs.items()},
        "source_names": {k: source_names[k] for k in inputs},
        "rows": len(frame),
        "as_of": end_date.isoformat(),
    }

    existing_sh = load_json_if_exists(data_dir / "gold_score_history.json", {"snapshots": []})
    snapshots = append_score_snapshot(existing_sh.get("snapshots", []), context)
    legacy_ref, current_ref = build_gold_references(frame, history, provenance)

    frame.to_csv(data_dir / "gold_macro_daily.csv", index=False, float_format="%.10g")
    (data_dir / "gold_series_history.json").write_text(json.dumps({"series": history}, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    (data_dir / "gold_macro_latest.json").write_text(json.dumps(latest_payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (data_dir / "gold_context_latest.json").write_text(json.dumps(context, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (data_dir / "gold_macro_metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (data_dir / "gold_spot_latest.json").write_text(json.dumps(spot, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    (data_dir / "gold_score_history.json").write_text(json.dumps({"snapshots": snapshots}, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    (data_dir / "gold_score_reference.json").write_text(json.dumps(legacy_ref, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    (data_dir / "gold_score_reference_current.json").write_text(json.dumps(current_ref, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")

    return {"generated_at": generated_at, "rows": len(frame), "errors": context_errors}


def write_gold_snapshot_artifacts(work_dir: Path, out_project_dir: Path) -> None:
    """Write precomputed gold snapshot files into out_project_dir."""
    gold_root = work_dir / "gold"
    data_dir = gold_root / "data"
    out_project_dir.mkdir(parents=True, exist_ok=True)
    reg_dir = out_project_dir / "regressions"
    reg_dir.mkdir(parents=True, exist_ok=True)

    meta = load_json_if_exists(gold_root / "project.json", {"id": "gold", "name": "Gold (금)", "ticker": "IAU", "mode": "gold-legacy"})
    causal = load_json_if_exists(gold_root / "causalPaths.json", {"seriesKeys": {}, "edges": []})
    sources = load_json_if_exists(gold_root / "sources.json", None)
    decisions = load_json_if_exists(gold_root / "decisionVersions.json", [])

    macro_meta = load_json_if_exists(data_dir / "gold_macro_metadata.json", {})
    latest = load_json_if_exists(data_dir / "gold_macro_latest.json", {})
    context = load_json_if_exists(data_dir / "gold_context_latest.json", {})
    spot = load_json_if_exists(data_dir / "gold_spot_latest.json", {"status": "unavailable", "fetched_at": None})
    series_raw = (data_dir / "gold_series_history.json").read_bytes()
    series_payload = json.loads(series_raw.decode("utf-8"))
    series_map = series_payload.get("series", {})
    source_sha = hashlib.sha256(series_raw).hexdigest()

    sh = load_json_if_exists(data_dir / "gold_score_history.json", {"snapshots": []})
    ref = load_json_if_exists(data_dir / "gold_score_reference.json", {"points": []})
    five_axis = load_json_if_exists(data_dir / "gold_score_reference_five_axis.json", {"points": []})
    current_ref = load_json_if_exists(data_dir / "gold_score_reference_current.json", {"points": []})

    project_payload = {
        "id": "gold",
        "mode": "gold-legacy",
        "meta": meta,
        "status": {
            "metadata": macro_meta,
            "latest": latest,
            "context": context,
            "spot": spot,
            "generated_at": macro_meta.get("generated_at"),
            "as_of": macro_meta.get("as_of"),
        },
        "sources": sources,
        "causal": causal,
        "decisions": decisions,
        "capabilities": {
            "historyCsv": True,
            "scoreHistory": True,
            "correlations": True,
            "regressionModels": ["four-axis", "legacy"],
            "regressionYears": [1, 3, 5, 10],
            "regressionLags": [0],
            "modelComparison": False,
        },
    }
    (out_project_dir / "project.json").write_text(json.dumps(project_payload, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    (out_project_dir / "series.json").write_text(
        json.dumps(
            {
                "project": "gold",
                "generated_at": macro_meta.get("generated_at"),
                "series": series_map,
                "errors": context.get("errors", {}),
            },
            ensure_ascii=False,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )
    csv_text = (data_dir / "gold_macro_daily.csv").read_text(encoding="utf-8")
    (out_project_dir / "history.csv").write_text(csv_text, encoding="utf-8")
    (out_project_dir / "score_history.json").write_text(
        json.dumps(
            {
                "snapshots": sh.get("snapshots", []),
                "reference": ref,
                "five_axis_reference": five_axis,
                "current_reference": current_ref,
            },
            ensure_ascii=False,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )

    corr_payload = build_gold_correlations(series_map, causal)
    (out_project_dir / "correlations.json").write_text(json.dumps(corr_payload, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")

    legacy_reg = build_legacy_gold_regression(series_map, source_sha256=source_sha)
    (reg_dir / "legacy.json").write_text(json.dumps(legacy_reg, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    for years in (1, 3, 5, 10):
        four_axis = build_four_axis_gold_regression(
            series_map,
            current_ref.get("points", []),
            years=years,
            as_of=macro_meta.get("as_of"),
        )
        (reg_dir / f"four-axis_{years}_0.json").write_text(json.dumps(four_axis, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
