"""Signal and score calculations ported from 2-gold-tracker (pure functions)."""
from __future__ import annotations

import numpy as np
import pandas as pd

COMPOSITE_WEIGHTS = {
    "real_yield": 0.30 / 0.85,
    "dollar": 0.20 / 0.85,
    "etf_confirmation": 0.15 / 0.85,
    "structural_risk": 0.20 / 0.85,
}
EXPLANATORY_ONLY = (
    "treasury_10y",
    "breakeven_10y",
    "term_premium_10y",
    "pce_index",
    "core_pce_index",
    "nasdaq_100",
    "interest_gdp_pct",
    "debt_gdp_pct",
)


def score_signal(score: float, thresholds: dict | None = None) -> str:
    t = thresholds or {}
    if score >= t.get("strongBullish", 1.0):
        return "strong_bullish"
    if score >= t.get("bullish", 0.3):
        return "bullish"
    if score <= t.get("strongBearish", -1.0):
        return "strong_bearish"
    if score <= t.get("bearish", -0.3):
        return "bearish"
    return "neutral"


def compute_liquidity_signals(inputs: dict[str, pd.Series]) -> dict[str, float]:
    """Bounded [-1, 1] signals for HY spread (20d change z) and CFTC net (4w change z)."""
    signals: dict[str, float] = {}
    hy = inputs.get("hy_spread")
    if hy is not None:
        clean = hy.dropna().sort_index()
        if len(clean) >= 25:
            diff = (clean - clean.shift(20)) * 100
            win = min(252, max(5, len(diff.dropna())))
            hist = diff.rolling(win, min_periods=min(20, win))
            std = float(hist.std().iloc[-1])
            if pd.notna(std) and std > 0:
                z = float((diff.iloc[-1] - hist.mean().iloc[-1]) / std)
                signals["hy_spread"] = max(-1.0, min(1.0, z / 2))
        elif len(clean) >= 2:
            change_bp = float((clean.iloc[-1] - clean.iloc[0]) * 100)
            signals["hy_spread"] = max(-1.0, min(1.0, change_bp / 50.0))
    cftc = inputs.get("cftc_managed_money_net")
    if cftc is not None:
        clean = cftc.dropna().sort_index()
        if len(clean) >= 10:
            diff = clean - clean.shift(4)
            win = min(52, max(5, len(diff.dropna())))
            hist = diff.rolling(win, min_periods=min(8, win))
            std = float(hist.std().iloc[-1])
            if pd.notna(std) and std > 0:
                z = float((diff.iloc[-1] - hist.mean().iloc[-1]) / std)
                signals["cftc_managed_money_net"] = max(-1.0, min(1.0, z / 2))
        elif len(clean) >= 2:
            change = float(clean.iloc[-1] - clean.iloc[0])
            signals["cftc_managed_money_net"] = max(-1.0, min(1.0, change / 20000.0))
    return signals


def build_composite_score(core: pd.Series, context: dict) -> dict:
    """Four-axis latest-only heuristic with proportionally normalized weights."""
    signals: dict[str, float] = {}
    for key, z_key in (
        ("real_yield_10y", "real_yield_z"),
        ("dollar_index", "dollar_z"),
        ("vix", "vix_z"),
    ):
        if pd.notna(core[z_key]):
            signals[key] = max(-1.0, min(1.0, float(core[z_key]) / 2))
    for key in ("etf_flow_usd_mn", "central_bank_net_tonnes"):
        item = context.get("demand", {}).get(key)
        if item:
            value = item["value"]
            streak = item["positive_streak"]
            signals[key] = (1.0 if streak >= 3 else 0.5) if value > 0 else (-0.5 if value < 0 else 0.0)
    required = ("real_yield_10y", "dollar_index", "etf_flow_usd_mn", "central_bank_net_tonnes", "vix")
    missing = [key for key in required if key not in signals]
    contributions = (
        {
            "real_yield_10y": round(-2 * COMPOSITE_WEIGHTS["real_yield"] * signals["real_yield_10y"], 6),
            "dollar_index": round(-2 * COMPOSITE_WEIGHTS["dollar"] * signals["dollar_index"], 6),
            "etf_flow_usd_mn": round(2 * COMPOSITE_WEIGHTS["etf_confirmation"] * signals["etf_flow_usd_mn"], 6),
            "central_bank_net_tonnes": round(2 * COMPOSITE_WEIGHTS["structural_risk"] * 0.6 * signals["central_bank_net_tonnes"], 6),
            "vix": round(2 * COMPOSITE_WEIGHTS["structural_risk"] * 0.4 * signals["vix"], 6),
        }
        if not missing
        else {}
    )
    axis_contributions = (
        {
            "real_yield": contributions["real_yield_10y"],
            "dollar": contributions["dollar_index"],
            "etf_confirmation": contributions["etf_flow_usd_mn"],
            "structural_risk": round(contributions["central_bank_net_tonnes"] + contributions["vix"], 6),
        }
        if not missing
        else {}
    )
    score = round(sum(axis_contributions.values()), 6) if not missing else None
    return {
        "score": score,
        "signal": score_signal(score) if score is not None else None,
        "contributions": contributions,
        "axis_contributions": axis_contributions,
        "inputs": signals,
        "missing": missing,
        "weights": COMPOSITE_WEIGHTS,
        "explanatory_only": list(EXPLANATORY_ONLY),
    }


def positive_streak(values: list[tuple[str, float]]) -> int:
    count = 0
    next_month = None
    for month, value in reversed(values):
        current = pd.Period(month, freq="M")
        if value <= 0 or (next_month is not None and current + 1 != next_month):
            break
        count += 1
        next_month = current
    return count


def compute_driver_tier(
    series_map: dict[str, dict],
    tier_cfg: dict,
    thresholds: dict | None = None,
) -> dict:
    """Compute a bounded Z-score weighted tier without zero-imputation or renormalization."""
    drivers = tier_cfg.get("drivers", [])
    label = tier_cfg.get("label", "보조 점수")
    description = tier_cfg.get("description", "")
    weights = {d["axisKey"]: d["weight"] for d in drivers}
    axis_labels = {d["axisKey"]: d["label"] for d in drivers}
    available_keys = [
        d["key"]
        for d in drivers
        if d["key"] in series_map and len(series_map[d["key"]].get("points", [])) >= 40
    ]
    if len(available_keys) != len(drivers) or not drivers:
        return {
            "label": label,
            "description": description,
            "weights": weights,
            "axisLabels": axis_labels,
            "latest": None,
            "missing": [d["key"] for d in drivers if d["key"] not in available_keys],
            "points": [],
        }

    frames = {}
    for d in drivers:
        pts = series_map[d["key"]]["points"]
        idx = pd.to_datetime([p["time"] for p in pts])
        s = pd.Series([p["value"] for p in pts], index=idx, dtype=float).sort_index()
        frames[d["key"]] = s[~s.index.duplicated(keep="last")]

    union_idx = pd.DatetimeIndex(sorted(set().union(*(s.index for s in frames.values()))))
    union_idx = union_idx[union_idx.day_of_week < 5]
    window = int(tier_cfg.get("rollingWindow", 252))
    shift_n = int(tier_cfg.get("changeSessions", 20))
    clip = float(tier_cfg.get("clip", 2.0))
    scale_mode = "clip_z" if tier_cfg.get("perSeriesZ") else "half_z"
    z_cols: dict[str, pd.Series] = {}

    for d in drivers:
        k = d["key"]
        raw = frames[k]
        if tier_cfg.get("perSeriesZ"):
            ctype = d.get("changeType", "diff")
            if ctype == "diff":
                chg_own = raw - raw.shift(shift_n)
            elif ctype == "log_change":
                pos = raw.where(raw > 0)
                chg_own = (np.log(pos) - np.log(pos).shift(shift_n)) * 100
            else:
                chg_own = raw / raw.shift(shift_n) - 1
            hist = chg_own.rolling(window, min_periods=window)
            std = hist.std().where(hist.std() > 1e-12)
            z_own = ((chg_own - hist.mean()) / std).clip(-clip, clip)
            union = z_own.index.union(union_idx)
            ff = z_own.reindex(union).sort_index().ffill().reindex(union_idx)
            obs = pd.Series(z_own.index, index=z_own.index).reindex(union).sort_index().ffill().reindex(union_idx)
            age = pd.Series(union_idx, index=union_idx) - obs
            z_cols[k] = ff.where(age <= pd.Timedelta(days=10))
        else:
            union = raw.index.union(union_idx)
            ff = raw.reindex(union).sort_index().ffill().reindex(union_idx)
            obs = pd.Series(raw.index, index=raw.index).reindex(union).sort_index().ffill().reindex(union_idx)
            age = pd.Series(union_idx, index=union_idx) - obs
            s_aligned = ff.where(age <= pd.Timedelta(days=10))
            ctype = d.get("changeType")
            if ctype == "diff":
                chg = s_aligned - s_aligned.shift(shift_n)
            elif ctype == "log_change":
                pos = s_aligned.where(s_aligned > 0)
                chg = (np.log(pos) - np.log(pos).shift(shift_n)) * 100
            else:
                chg = s_aligned / s_aligned.shift(shift_n) - 1
            hist = chg.rolling(window, min_periods=min(60, window))
            std = hist.std().where(hist.std() > 1e-12)
            z = (chg - hist.mean()) / std
            z_cols[k] = (z / 2).clip(-1.0, 1.0)

    points = []
    for dt in union_idx:
        row_axes: dict[str, float] = {}
        ok = True
        for d in drivers:
            val = z_cols[d["key"]].loc[dt]
            if pd.isna(val):
                ok = False
                break
            sign = float(d.get("sign", 1))
            weight = float(d["weight"])
            factor = 1.0 if scale_mode == "clip_z" else 2.0
            row_axes[d["axisKey"]] = round(factor * weight * sign * float(val), 6)
        if ok:
            total = round(sum(row_axes.values()), 6)
            points.append(
                {
                    "as_of": dt.date().isoformat(),
                    "recorded_at": f"{dt.date().isoformat()}T00:00:00+00:00",
                    "score": total,
                    "signal": score_signal(total, thresholds),
                    "axis_contributions": row_axes,
                }
            )
        elif points:
            points.append(
                {
                    "as_of": dt.date().isoformat(),
                    "recorded_at": f"{dt.date().isoformat()}T00:00:00+00:00",
                    "score": None,
                    "signal": None,
                    "axis_contributions": {},
                }
            )

    latest_valid = next((p for p in reversed(points) if p["score"] is not None), None)
    return {
        "label": label,
        "description": description,
        "weights": weights,
        "axisLabels": axis_labels,
        "latest": latest_valid,
        "missing": [] if latest_valid else [d["key"] for d in drivers],
        "points": points[-520:],
    }


def compute_project_scores(series_map: dict[str, dict], scoring_cfg: dict | None) -> dict:
    """Two-tier honest scoring: computable proxy series + full composite (null if any axis missing)."""
    if not scoring_cfg:
        return {"proxy": None, "composite": None}

    thresholds = scoring_cfg.get("thresholds")
    proxy_cfg = scoring_cfg.get("proxy")
    proxy_result = compute_driver_tier(series_map, proxy_cfg, thresholds) if proxy_cfg else None

    comp_cfg = scoring_cfg.get("composite")
    comp_result = None
    if comp_cfg:
        if comp_cfg.get("drivers"):
            tier = compute_driver_tier(series_map, comp_cfg, thresholds)
            latest = tier["latest"]
            comp_result = {
                "label": comp_cfg.get("label", "4축 통합 점수"),
                "description": comp_cfg.get("description", ""),
                "score": latest["score"] if latest else None,
                "signal": latest["signal"] if latest else None,
                "as_of": latest["as_of"] if latest else None,
                "axis_contributions": latest["axis_contributions"] if latest else {},
                "axisLabels": tier["axisLabels"],
                "missing": tier["missing"],
                "weights": tier["weights"],
                "latest": latest,
                "points": tier["points"],
                "note": comp_cfg.get("note", "필수 축 시계열 확보 전까지 점수를 null로 유지합니다."),
            }
        else:
            required = comp_cfg.get("requiredKeys", [])
            missing = [k for k in required if k not in series_map or len(series_map[k].get("points", [])) < 12]
            comp_result = {
                "label": comp_cfg.get("label", "4축 통합 점수"),
                "score": None,
                "signal": None,
                "missing": missing,
                "weights": comp_cfg.get("weights", {}),
                "note": comp_cfg.get("note", "필수 축 시계열 확보 전까지 점수를 null로 유지합니다."),
            }

    return {"proxy": proxy_result, "composite": comp_result}
