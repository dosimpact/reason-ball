"""Preserve collected snapshots; keep retrospective reference series separate."""
from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from domains.trackers.analysis.scoring import COMPOSITE_WEIGHTS, score_signal


def append_score_snapshot(snapshots: list[dict], context: dict) -> list[dict]:
    composite = context.get("composite", {})
    if not context.get("generated_at"):
        return list(snapshots)
    score = composite.get("score")
    if score is not None and not math.isfinite(score):
        raise ValueError("Score must be finite or missing")
    snapshot = {
        "recorded_at": context["generated_at"],
        "as_of": context.get("as_of"),
        "score": score,
        "signal": composite.get("signal"),
        "axis_contributions": composite.get("axis_contributions", {}),
        "missing": composite.get("missing", []),
        "context": context,
    }
    if any(item.get("recorded_at") == snapshot["recorded_at"] for item in snapshots):
        return list(snapshots)
    merged = [*snapshots, snapshot]
    merged.sort(key=lambda item: item["recorded_at"])
    return merged


def build_gold_references(
    daily: pd.DataFrame,
    series: dict,
    provenance: dict | None = None,
) -> tuple[dict, dict]:
    """Compute legacy four_axis_v1 and normalized four_axis_normalized_v1 references."""
    prov = provenance or {}
    monthly = {}
    for key in ("etf_flow_usd_mn", "central_bank_net_tonnes"):
        rows = []
        for point in series.get(key, {}).get("points", []):
            month = str(point["time"])[:7]
            period = pd.Period(month, freq="M")
            published = prov.get(key, {}).get(month, {}).get("published_at")
            available = (
                pd.Timestamp(published)
                if published
                else period.end_time.normalize() + pd.Timedelta(days=60)
            )
            rows.append(
                {
                    "month": month,
                    "value": point["value"],
                    "available": available,
                    "release_basis": "published" if published else "assumed_60d",
                }
            )
        monthly[key] = sorted(rows, key=lambda row: row["month"])

    legacy_points = []
    for _, row in daily.iterrows():
        if any(pd.isna(row[key]) for key in ("real_yield_z", "dollar_z", "vix_z")):
            continue
        day = pd.Timestamp(row["date"])
        demand = {}
        for key, rows in monthly.items():
            eligible = [item for item in rows if item["available"] <= day]
            if not eligible:
                continue
            latest = eligible[-1]
            if (day.to_period("M") - pd.Period(latest["month"], freq="M")).n > 4:
                continue
            streak, next_month = 0, None
            for item in reversed(eligible):
                period = pd.Period(item["month"], freq="M")
                if item["value"] <= 0 or (next_month is not None and period + 1 != next_month):
                    break
                streak += 1
                next_month = period
            value = latest["value"]
            demand[key] = {
                **latest,
                "available": latest["available"].date().isoformat(),
                "signal": (1 if streak >= 3 else 0.5) if value > 0 else (-0.5 if value < 0 else 0),
            }
        axes = {}
        if len(demand) == 2:
            clip = lambda value: max(-1.0, min(1.0, float(value) / 2))
            axes = {
                "real_yield": -0.7 * clip(row["real_yield_z"]),
                "dollar": -0.5 * clip(row["dollar_z"]),
                "etf_confirmation": 0.4 * demand["etf_flow_usd_mn"]["signal"],
                "structural_risk": 0.4 * (0.6 * demand["central_bank_net_tonnes"]["signal"] + 0.4 * clip(row["vix_z"])),
            }
        legacy_points.append(
            {
                "recorded_at": day.date().isoformat() + "T00:00:00+00:00",
                "as_of": day.date().isoformat(),
                "score": round(sum(axes.values()), 6) if axes else None,
                "signal": None,
                "axis_contributions": axes,
                "monthly_inputs": demand,
            }
        )

    now = datetime.now(UTC).isoformat()
    legacy_weights = {"real_yield": 0.35, "dollar": 0.25, "etf_confirmation": 0.20, "structural_risk": 0.20}
    legacy = {
        "model": "four_axis_v1",
        "weights": legacy_weights,
        "generated_at": now,
        "method": "Current source vintages. Known release dates honored; otherwise month-end + 60 calendar days assumed. Not a point-in-time backtest.",
        "points": legacy_points,
    }
    current_points = []
    for point in legacy_points:
        old_axes = point.get("axis_contributions", {})
        axes = (
            {
                key: round(old_axes[key] * weight / legacy_weights[key], 6)
                for key, weight in COMPOSITE_WEIGHTS.items()
            }
            if all(key in old_axes and legacy_weights.get(key) for key in COMPOSITE_WEIGHTS)
            else {}
        )
        score = round(sum(axes.values()), 6) if axes else None
        current_points.append(
            {
                **point,
                "score": score,
                "signal": score_signal(score) if score is not None else None,
                "axis_contributions": axes,
            }
        )
    current = {
        "model": "four_axis_normalized_v1",
        "weights": COMPOSITE_WEIGHTS,
        "generated_at": now,
        "method": "Current normalized four-axis formula applied to historical inputs; monthly releases use published dates or month-end +60 days. Revised source vintages; not a point-in-time backtest.",
        "points": current_points,
    }
    return legacy, current


def load_json_if_exists(path: Path, default: dict) -> dict:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))
