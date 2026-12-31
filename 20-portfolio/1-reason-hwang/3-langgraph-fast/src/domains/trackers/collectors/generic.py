"""Generic (copper, BTC, template) tracker collection and snapshot builder (CLI only)."""
from __future__ import annotations

import json
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from domains.trackers.analysis.btc_comparison import build_btc_model_comparison
from domains.trackers.analysis.correlations import build_generic_correlations
from domains.trackers.analysis.regression import build_generic_regression
from domains.trackers.analysis.scoring import compute_project_scores
from domains.trackers.collectors.providers import (
    fetch_fred,
    fetch_yahoo_daily,
    sanitize_error,
)
from domains.trackers.snapshot import ALLOWED_LAGS, ALLOWED_YEARS


def compute_trends(series_map: dict[str, dict], indicators: list[dict]) -> dict[str, dict]:
    meta_by_key = {item["key"]: item for item in indicators}
    trends: dict[str, dict] = {}
    for key, item in series_map.items():
        pts = item.get("points", [])
        if len(pts) < 2:
            continue
        frame = pd.DataFrame(pts)
        idx = pd.to_datetime(frame["time"], errors="coerce")
        vals = pd.to_numeric(frame["value"], errors="coerce")
        clean = pd.Series(vals.to_numpy(dtype=float), index=idx).dropna().sort_index()
        clean = clean[~clean.index.duplicated(keep="last")]
        if len(clean) < 2:
            continue
        freq = item.get("frequency") or meta_by_key.get(key, {}).get("frequency", "일간")
        unit = item.get("unit") or meta_by_key.get(key, {}).get("unit", "")
        cur_dt, cur_val = clean.index[-1], float(clean.iloc[-1])
        if freq in ("월간", "분기", "연간"):
            cadence = "MoM" if freq == "월간" else "QoQ" if freq == "분기" else "YoY"
            pcode = "M" if freq == "월간" else "Q" if freq == "분기" else "Y"
            prev_dt, prev_val = clean.index[-2], float(clean.iloc[-2])
            if pd.Period(cur_dt, freq=pcode).ordinal - pd.Period(prev_dt, freq=pcode).ordinal != 1:
                continue
            if unit in ("%", "%p"):
                out_unit, change = "pp", cur_val - prev_val
            else:
                if prev_val == 0:
                    continue
                out_unit, change = "%", (cur_val / prev_val - 1) * 100
        else:
            cadence = "WoW"
            anchor = cur_dt - pd.Timedelta(days=7)
            cands = clean.loc[clean.index <= anchor]
            if cands.empty or anchor - cands.index[-1] > pd.Timedelta(days=5):
                continue
            prev_dt, prev_val = cands.index[-1], float(cands.iloc[-1])
            if unit in ("%", "%p"):
                out_unit, change = "bp", (cur_val - prev_val) * 100
            else:
                if prev_val == 0:
                    continue
                out_unit, change = "%", (cur_val / prev_val - 1) * 100
        trends[key] = {
            "cadence": cadence,
            "change": round(change, 4),
            "unit": out_unit,
            "base_date": prev_dt.date().isoformat(),
            "current_date": cur_dt.date().isoformat(),
        }
    return trends


def merge_manual_observations(series_map: dict[str, dict], manual_csv: Path, indicators: list[dict]) -> None:
    if not manual_csv.is_file():
        return
    frame = pd.read_csv(manual_csv)
    if not {"key", "time", "value"}.issubset(frame.columns):
        return
    meta_by_key = {item["key"]: item for item in indicators}
    for key, group in frame.groupby("key"):
        meta = meta_by_key.get(str(key), {})
        existing = series_map.get(
            str(key),
            {
                "unit": meta.get("unit", ""),
                "frequency": meta.get("frequency", "월간"),
                "source": f"{meta.get('source', 'Manual')} (수동 보완)",
                "points": [],
            },
        )
        by_time = {p["time"]: p["value"] for p in existing["points"]}
        for _, row in group.iterrows():
            val = pd.to_numeric(row["value"], errors="coerce")
            t = str(row["time"]).strip()
            if pd.isna(val) or not np.isfinite(val) or not t:
                continue
            by_time[t] = float(val)
        if by_time:
            existing["points"] = [{"time": t, "value": v} for t, v in sorted(by_time.items())]
            series_map[str(key)] = existing


def collect_generic_workspace(
    work_dir: Path,
    project_id: str,
    *,
    years: int = 5,
    end: date | None = None,
    api_key: str | None = None,
) -> dict[str, Any]:
    """Collect fresh data for a generic project into work_dir/{project_id}/data."""
    project_dir = work_dir / project_id
    sources = json.loads((project_dir / "sources.json").read_text(encoding="utf-8"))
    indicators = sources.get("indicators", [])
    meta = json.loads((project_dir / "project.json").read_text(encoding="utf-8"))
    data_dir = project_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    history_path = data_dir / "series_history.json"
    existing = json.loads(history_path.read_text(encoding="utf-8")).get("series", {}) if history_path.is_file() else {}

    end_date = end or date.today()
    start_date = end_date - timedelta(days=round(years * 365.25))
    key = api_key if api_key is not None else (os.getenv("FRED_API_KEY") or None)
    secrets = (key,) if key else ()

    collected: dict[str, dict] = {}
    errors: dict[str, str] = {}
    for item in indicators:
        skey = item["key"]
        fred_id = item.get("fredSeriesId")
        yahoo_sym = item.get("yahooSymbol")
        if fred_id:
            try:
                ser = fetch_fred(fred_id, start_date, end_date, key)
                collected[skey] = {
                    "unit": item.get("unit", ""),
                    "frequency": item.get("frequency", ""),
                    "source": f"FRED {fred_id}",
                    "stale": False,
                    "points": [{"time": ts.date().isoformat(), "value": float(v)} for ts, v in ser.items()],
                }
            except (RuntimeError, ValueError, KeyError, TypeError, OSError) as exc:
                errors[skey] = sanitize_error(exc, secrets)
                if skey in existing:
                    collected[skey] = {**existing[skey], "stale": True}
        elif yahoo_sym:
            try:
                pts = fetch_yahoo_daily(yahoo_sym, years=years)
                if pts:
                    collected[skey] = {
                        "unit": item.get("unit", ""),
                        "frequency": item.get("frequency", "일간"),
                        "source": f"Yahoo {yahoo_sym}",
                        "stale": False,
                        "points": pts,
                    }
                else:
                    errors[skey] = f"Yahoo {yahoo_sym}: empty series"
                    if skey in existing:
                        collected[skey] = {**existing[skey], "stale": True}
            except (RuntimeError, ValueError, KeyError, TypeError, OSError) as exc:
                errors[skey] = sanitize_error(exc, secrets)
                if skey in existing:
                    collected[skey] = {**existing[skey], "stale": True}

    merge_manual_observations(collected, data_dir / "manual_observations.csv", indicators)
    trends = compute_trends(collected, indicators)
    scores = compute_project_scores(collected, meta.get("scoring"))
    generated_at = datetime.now(UTC).isoformat()
    payload = {
        "project": project_id,
        "generated_at": generated_at,
        "series": collected,
        "trends": trends,
        "scores": scores,
        "errors": errors,
    }
    history_path.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    return payload


def write_generic_snapshot_artifacts(work_dir: Path, project_id: str, out_project_dir: Path) -> None:
    """Write precomputed generic project artifacts (copper, BTC) into out_project_dir."""
    project_dir = work_dir / project_id
    data_dir = project_dir / "data"
    out_project_dir.mkdir(parents=True, exist_ok=True)
    reg_dir = out_project_dir / "regressions"
    reg_dir.mkdir(parents=True, exist_ok=True)

    meta = json.loads((project_dir / "project.json").read_text(encoding="utf-8"))
    sources = json.loads((project_dir / "sources.json").read_text(encoding="utf-8")) if (project_dir / "sources.json").is_file() else {"indicators": []}
    causal = json.loads((project_dir / "causalPaths.json").read_text(encoding="utf-8")) if (project_dir / "causalPaths.json").is_file() else {"nodes": [], "edges": []}
    decisions = json.loads((project_dir / "decisionVersions.json").read_text(encoding="utf-8")) if (project_dir / "decisionVersions.json").is_file() else []
    history = json.loads((data_dir / "series_history.json").read_text(encoding="utf-8")) if (data_dir / "series_history.json").is_file() else {"series": {}, "trends": {}, "scores": {"proxy": None, "composite": None}, "errors": {}}
    series_map = history.get("series", {})
    indicators = sources.get("indicators", [])

    scores = history.get("scores") or compute_project_scores(series_map, meta.get("scoring"))
    trends = history.get("trends") or compute_trends(series_map, indicators)
    proxy_points = (scores.get("proxy") or {}).get("points", [])
    comp_points = (scores.get("composite") or {}).get("points", [])

    project_payload = {
        "id": project_id,
        "mode": "generic",
        "meta": meta,
        "status": {
            "generated_at": history.get("generated_at"),
            "as_of": meta.get("asOfDate"),
            "price_as_of": meta.get("priceAsOf"),
            "errors": history.get("errors", {}),
            "trends": trends,
            "scores": {
                "proxy": {k: v for k, v in (scores.get("proxy") or {}).items() if k != "points"} if scores.get("proxy") else None,
                "composite": {k: v for k, v in (scores.get("composite") or {}).items() if k != "points"} if scores.get("composite") else None,
            },
        },
        "sources": sources,
        "causal": causal,
        "decisions": decisions,
        "capabilities": {
            "historyCsv": False,
            "scoreHistory": True,
            "correlations": True,
            "regressionModels": ["project"],
            "regressionYears": list(ALLOWED_YEARS),
            "regressionLags": list(ALLOWED_LAGS),
            "modelComparison": project_id == "btc",
        },
    }
    (out_project_dir / "project.json").write_text(json.dumps(project_payload, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    (out_project_dir / "series.json").write_text(
        json.dumps(
            {
                "project": project_id,
                "generated_at": history.get("generated_at"),
                "series": series_map,
                "errors": history.get("errors", {}),
            },
            ensure_ascii=False,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )
    (out_project_dir / "score_history.json").write_text(
        json.dumps(
            {
                "snapshots": [],
                "reference": {"points": comp_points},
                "proxy_reference": {"points": proxy_points},
                "composite_reference": {"points": comp_points},
            },
            ensure_ascii=False,
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
    )

    corr_payload = build_generic_correlations(series_map, causal, indicators)
    (out_project_dir / "correlations.json").write_text(json.dumps(corr_payload, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")

    for years in ALLOWED_YEARS:
        for lag in ALLOWED_LAGS:
            reg = build_generic_regression(series_map, meta, indicators, years=years, lag=lag)
            (reg_dir / f"project_{years}_{lag}.json").write_text(json.dumps(reg, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")

    if project_id == "btc":
        mc_path = data_dir / "model_comparison.json"
        if mc_path.is_file():
            mc = json.loads(mc_path.read_text(encoding="utf-8"))
            mc.setdefault("status", "ready")
        else:
            mc = build_btc_model_comparison(series_map, meta)
        (out_project_dir / "model_comparison.json").write_text(json.dumps(mc, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
