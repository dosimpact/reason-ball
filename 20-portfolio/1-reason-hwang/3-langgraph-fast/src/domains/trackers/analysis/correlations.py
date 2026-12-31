"""Pairwise descriptive correlations for gold and generic tracker projects."""
from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd
from scipy.stats import pearsonr

GOLD_FREQUENCIES = {"일간": ("일간", "B", 0), "주간": ("주간", "W-SUN", 1), "월간": ("월간", "M", 2), "분기": ("분기", "Q", 3), "연간": ("연간", "Y", 4)}
GENERIC_FREQUENCIES = {"일간(7일)": ("일간", "D", 0), "일간": ("일간", "B", 1), "주간": ("주간", "W-SUN", 2), "월간": ("월간", "M", 3), "분기": ("분기", "Q", 4), "연간": ("연간", "Y", 5)}
FLOWS = {"etf_flow_usd_mn", "central_bank_net_tonnes"}
GOLD_LOG_CHANGES = {"gold_price", "dollar_index", "nasdaq_100", "pce_index", "core_pce_index"}
LOG_UNITS = {"USD", "USD/톤", "USD/lb", "USD/주", "USD/oz", "지수"}
TRANSFORM_LABELS = {"level": "종가/수준", "diff": "변화량", "log_change": "로그 변화율", "value": "관측값"}
GOLD_VARIANTS = (("log_change", "로그 변화율 (%)"), ("diff", "가격 변화량 (USD/oz)"), ("level", "종가 (USD/oz)"))
TARGET_VARIANTS = (("log_change", "로그 변화율 (%)"), ("diff", "가격 변화량"), ("level", "종가/수준"))
MIN_N = 10


def _default_gold_transform(key: str) -> str:
    if key in FLOWS:
        return "value"
    if key in GOLD_LOG_CHANGES:
        return "log_change"
    return "diff"


def _default_generic_transform(item: dict) -> str:
    unit = item.get("unit", "")
    if "잉여" in unit or "백만" in unit:
        return "value"
    if unit in LOG_UNITS:
        return "log_change"
    return "diff"


def prepare_series(item: dict, freq: str, transform: str) -> pd.Series:
    points = item.get("points", [])
    if not points:
        raise ValueError("원본 시계열이 없습니다")
    frame = pd.DataFrame(points)
    dates = pd.to_datetime(frame["time"], errors="coerce")
    values = pd.to_numeric(frame["value"], errors="coerce")
    valid = dates.notna() & values.notna() & np.isfinite(values)
    raw = pd.Series(values[valid].to_numpy(dtype=float), index=pd.DatetimeIndex(dates[valid])).sort_index()
    raw = raw[~raw.index.duplicated(keep="last")]
    if raw.empty:
        raise ValueError("유효 관측치가 없습니다")
    if freq == "D":
        raw = raw.reindex(pd.date_range(raw.index.min(), raw.index.max(), freq="D"))
    elif freq == "B":
        raw = raw[raw.index.day_of_week < 5]
        raw = raw.reindex(pd.bdate_range(raw.index.min(), raw.index.max()))
    else:
        raw.index = raw.index.to_period(freq)
        raw = raw.groupby(level=0).last()
        raw = raw.reindex(pd.period_range(raw.index.min(), raw.index.max(), freq=freq))
    if transform in ("value", "level"):
        return raw
    if transform == "log_change":
        return np.log(raw.where(raw > 0)).diff() * 100
    return raw.diff()


def compute_pair_stats(
    series_a: dict,
    series_b: dict,
    freq: str,
    transform_a: str,
    transform_b: str,
) -> dict:
    xa = prepare_series(series_a, freq, transform_a)
    xb = prepare_series(series_b, freq, transform_b)
    joined = pd.concat([xa, xb], axis=1).replace([np.inf, -np.inf], np.nan).dropna()
    result: dict = {
        "correlation": None,
        "p_value": None,
        "n": len(joined),
        "source_transform": TRANSFORM_LABELS.get(transform_a, transform_a),
        "target_transform": TRANSFORM_LABELS.get(transform_b, transform_b),
        "start": str(joined.index[0]) if len(joined) else None,
        "end": str(joined.index[-1]) if len(joined) else None,
        "observations": [
            {"period": str(period), "x": float(a), "y": float(b)}
            for period, a, b in joined.itertuples(name=None)
        ],
    }
    if len(joined) < MIN_N:
        result["error"] = f"동일 주기 유효 관측치 부족 (최소 {MIN_N}개)"
    elif joined.iloc[:, 0].std() <= 1e-12 or joined.iloc[:, 1].std() <= 1e-12:
        result["error"] = "변동이 없는 지표가 있어 계산할 수 없습니다"
    else:
        r, p = pearsonr(joined.iloc[:, 0], joined.iloc[:, 1])
        if np.isfinite(r) and np.isfinite(p):
            result["correlation"] = round(float(r), 4)
            result["p_value"] = round(float(p), 4)
        else:
            result["error"] = "상관계수를 계산할 수 없습니다"
    return result


def build_gold_correlations(history: dict, causal_config: dict) -> dict:
    results = []
    for edge in causal_config.get("edges", []):
        source, target = edge["source"], edge["target"]
        x = causal_config["seriesKeys"][source]
        y = causal_config["seriesKeys"][target]
        result: dict = {
            "id": f"{source}-{target}",
            "source": x,
            "target": y,
            "correlation": None,
            "p_value": None,
            "n": 0,
            "observations": [],
        }
        try:
            fx = GOLD_FREQUENCIES[history[x]["frequency"]]
            fy = GOLD_FREQUENCIES[history[y]["frequency"]]
            label, freq, _ = max((fx, fy), key=lambda f: f[2])
            x_default, y_default = _default_gold_transform(x), _default_gold_transform(y)
            result["frequency"] = label
            result.update(compute_pair_stats(history[x], history[y], freq, x_default, y_default))
            if "gold_price" in (x, y):
                variants = {}
                for vkey, vlabel in GOLD_VARIANTS:
                    xt = vkey if x == "gold_price" else x_default
                    yt = vkey if y == "gold_price" else y_default
                    variants[vkey] = {"key": vkey, "label": vlabel, **compute_pair_stats(history[x], history[y], freq, xt, yt)}
                result["gold_variants"] = variants
        except (KeyError, ValueError, TypeError, IndexError) as exc:
            result["error"] = f"자료 부족 또는 형식 오류: {exc}"
        results.append(result)
    return {"status": "ready", "generated_at": datetime.now(UTC).isoformat(), "pairs": results}


def build_generic_correlations(
    series_map: dict[str, dict],
    causal: dict | None,
    indicators: list[dict],
) -> dict:
    meta_by_key = {item["key"]: item for item in indicators}
    target_keys = {item["key"] for item in indicators if item.get("group") == "target"}
    node_series = {
        node["id"]: node.get("seriesKey")
        for node in (causal or {}).get("nodes", [])
        if node.get("seriesKey")
    }
    candidates: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str]] = set()
    for edge in (causal or {}).get("edges", []):
        sx = node_series.get(edge["source"])
        sy = node_series.get(edge["target"])
        if sx and sy and sx != sy and sx in series_map and sy in series_map:
            candidates.append((edge["id"], sx, sy))
            seen.add((sx, sy))
            seen.add((sy, sx))
    primary_target = next((k for k in ("copper_hg", "cper_close", "copper_global") if k in series_map), None)
    if primary_target is None:
        primary_target = next((k for k in target_keys if k in series_map), None)
    if primary_target:
        for key in series_map:
            if key == primary_target or (key, primary_target) in seen:
                continue
            candidates.append((f"{key}_to_{primary_target}", key, primary_target))
            seen.add((key, primary_target))
            seen.add((primary_target, key))

    results: list[dict] = []
    for pair_id, sx, sy in candidates:
        sa, sb = series_map[sx], series_map[sy]
        fa = GENERIC_FREQUENCIES.get(sa.get("frequency", "월간"), ("월간", "M", 3))
        fb = GENERIC_FREQUENCIES.get(sb.get("frequency", "월간"), ("월간", "M", 3))
        freq_label, freq_code, _ = max((fa, fb), key=lambda f: f[2])
        da = _default_generic_transform(sa)
        db = _default_generic_transform(sb)
        try:
            stats = compute_pair_stats(sa, sb, freq_code, da, db)
            entry: dict = {"id": pair_id, "source": sx, "target": sy, "frequency": freq_label, **stats}
            if sx in target_keys or sy in target_keys:
                variants = {}
                for vkey, vlabel in TARGET_VARIANTS:
                    ta = vkey if sx in target_keys else da
                    tb = vkey if sy in target_keys else db
                    variants[vkey] = {"key": vkey, "label": vlabel, **compute_pair_stats(sa, sb, freq_code, ta, tb)}
                entry["target_variants"] = variants
            results.append(entry)
        except (KeyError, ValueError, TypeError, IndexError) as exc:
            results.append(
                {
                    "id": pair_id,
                    "source": sx,
                    "target": sy,
                    "frequency": freq_label,
                    "correlation": None,
                    "p_value": None,
                    "n": 0,
                    "observations": [],
                    "error": str(exc),
                    "source_transform": meta_by_key.get(sx, {}).get("unit"),
                    "target_transform": meta_by_key.get(sy, {}).get("unit"),
                }
            )
    return {"status": "ready", "generated_at": datetime.now(UTC).isoformat(), "pairs": results}
