"""Synthetic tests for tracker snapshot store, integrity, publish, rollback, and analysis."""
from __future__ import annotations

import json
import math
from datetime import date, timedelta
from pathlib import Path

import pytest

from domains.trackers.analysis.correlations import (
    build_generic_correlations,
    build_gold_correlations,
)
from domains.trackers.analysis.regression import (
    build_four_axis_gold_regression,
    build_generic_regression,
    build_legacy_gold_regression,
)
from domains.trackers.analysis.scoring import compute_project_scores, score_signal
from domains.trackers.snapshot import (
    TrackerNotFoundError,
    TrackerUnavailableError,
    TrackerValidationError,
    build_manifest,
    publish_snapshot,
    read_correlations,
    read_history_csv,
    read_model_comparison,
    read_project,
    read_projects,
    read_regression,
    read_score_history,
    read_series,
    rollback_snapshot,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def make_synthetic_snapshot(root: Path, snapshot_id: str, *, gold_price: float = 2500.0) -> Path:
    snap = root / snapshot_id
    projects = [
        {"id": "gold", "label": "Gold (금)", "ticker": "IAU", "underlying": "XAU/USD", "mode": "gold-legacy"},
        {"id": "copper", "label": "Copper (구리)", "ticker": "CPER", "underlying": "COMEX HG", "mode": "generic"},
        {"id": "btc", "label": "Bitcoin (비트코인)", "ticker": "BTC/USD", "underlying": "BTC/USD", "mode": "generic"},
    ]
    _write_json(snap / "projects/gold/project.json", {"id": "gold", "mode": "gold-legacy", "meta": {"name": "Gold"}, "status": {"latest": {"gold_price": gold_price}}})
    _write_json(snap / "projects/gold/series.json", {"project": "gold", "series": {"gold_price": {"unit": "USD/oz", "frequency": "일간", "points": [{"time": "2026-01-02", "value": gold_price}]}}})
    (snap / "projects/gold/history.csv").write_text(
        "date,gold_price,gold_20d_pct,real_yield_10y,real_yield_20d_change_bp,dollar_index,dollar_20d_pct,vix,vix_20d_pct,real_yield_z,dollar_z,vix_z,gold_macro_score\n"
        f"2026-01-02,{gold_price},0.01,2.1,5,120,0.01,15,0.0,0.1,0.1,0.0,0.2\n",
        encoding="utf-8",
    )
    _write_json(snap / "projects/gold/score_history.json", {"snapshots": [], "reference": {"points": []}, "current_reference": {"points": []}})
    _write_json(snap / "projects/gold/correlations.json", {
        "status": "ready",
        "pairs": [{
            "id": "real-gold",
            "source": "real_yield_10y",
            "target": "gold_price",
            "correlation": -0.42,
            "p_value": 0.01,
            "n": 24,
            "observations": [{"period": "2026-01", "x": 1.0, "y": -0.5}],
        }],
    })
    _write_json(snap / "projects/gold/regressions/legacy.json", {"status": "ready", "n": 100, "r2": 0.25, "coefficients": []})
    for yr in (1, 3, 5, 10):
        _write_json(snap / f"projects/gold/regressions/four-axis_{yr}_0.json", {"status": "unavailable", "years": yr, "lag": 0, "n": 4, "error": "표본 부족"})

    for pid in ("copper", "btc"):
        _write_json(snap / f"projects/{pid}/project.json", {"id": pid, "mode": "generic", "meta": {"name": pid}, "status": {}})
        _write_json(snap / f"projects/{pid}/series.json", {"project": pid, "series": {"x": {"unit": "지수", "frequency": "일간", "points": [{"time": "2026-01-02", "value": 100.0}]}}})
        _write_json(snap / f"projects/{pid}/score_history.json", {"snapshots": [], "reference": {"points": []}, "proxy_reference": {"points": []}, "composite_reference": {"points": []}})
        _write_json(snap / f"projects/{pid}/correlations.json", {"status": "ready", "pairs": []})
        for yr in (1, 3, 5, 10):
            for lag in (0, 1):
                _write_json(snap / f"projects/{pid}/regressions/project_{yr}_{lag}.json", {"status": "ready", "years": yr, "lag": lag, "n": 20, "r2": 0.1})
    _write_json(snap / "projects/btc/model_comparison.json", {"status": "ready", "models_common_sample": {"A_s_extended": {"label": "A"}}})
    build_manifest(snap, snapshot_id=snapshot_id, default_project="gold", projects=projects)
    return snap


def test_publish_pin_and_rollback(tmp_path: Path):
    build_root = tmp_path / "build"
    data_dir = tmp_path / "published"
    s1 = make_synthetic_snapshot(build_root, "snap-v1", gold_price=2500.0)
    s2 = make_synthetic_snapshot(build_root, "snap-v2", gold_price=2600.0)

    publish_snapshot(s1, data_dir)
    assert read_projects(data_dir)["snapshotId"] == "snap-v1"
    assert read_project("gold", "snap-v1", data_dir)["status"]["latest"]["gold_price"] == 2500.0

    # Publishing v2 does not mutate v1 reads (version pinning).
    publish_snapshot(s2, data_dir)
    assert read_projects(data_dir)["snapshotId"] == "snap-v2"
    assert read_project("gold", "snap-v1", data_dir)["status"]["latest"]["gold_price"] == 2500.0
    assert read_project("gold", "snap-v2", data_dir)["status"]["latest"]["gold_price"] == 2600.0

    # Rollback atomically switches pointer back.
    rollback_snapshot("snap-v1", data_dir)
    assert read_projects(data_dir)["snapshotId"] == "snap-v1"

    # Corrupting a file fails validation and checksum reads.
    bad = make_synthetic_snapshot(build_root, "snap-bad")
    (bad / "projects/gold/project.json").write_text('{"corrupted": true}\n', encoding="utf-8")
    with pytest.raises(TrackerUnavailableError):
        publish_snapshot(bad, data_dir)
    # Previous pointer remains intact.
    assert read_projects(data_dir)["snapshotId"] == "snap-v1"


def test_read_contracts_and_error_codes(tmp_path: Path):
    data_dir = tmp_path / "published"
    snap = make_synthetic_snapshot(tmp_path / "build", "snap-v1")
    publish_snapshot(snap, data_dir)

    summary_corr = read_correlations("gold", "snap-v1", override=data_dir)
    assert "observations" not in summary_corr["pairs"][0]
    detail_corr = read_correlations("gold", "snap-v1", pair="real-gold", override=data_dir)
    assert len(detail_corr["observations"]) == 1

    assert read_history_csv("gold", "snap-v1", override=data_dir).startswith("date,gold_price")
    with pytest.raises(TrackerNotFoundError):
        read_history_csv("copper", "snap-v1", override=data_dir)
    with pytest.raises(TrackerNotFoundError):
        read_model_comparison("copper", "snap-v1", override=data_dir)
    assert read_model_comparison("btc", "snap-v1", override=data_dir)["status"] == "ready"
    with pytest.raises(TrackerNotFoundError):
        read_series("gold", "snap-v1", key="missing_key", override=data_dir)

    # Regression validation rules
    assert read_regression("gold", "snap-v1", model="legacy", override=data_dir)["r2"] == 0.25
    assert read_regression("gold", "snap-v1", model="four-axis", years=1, lag=0, override=data_dir)["status"] == "unavailable"
    with pytest.raises(TrackerValidationError):
        read_regression("gold", "snap-v1", model="four-axis", years=1, lag=1, override=data_dir)
    with pytest.raises(TrackerValidationError):
        read_regression("gold", "snap-v1", model="legacy", years=3, override=data_dir)
    with pytest.raises(TrackerValidationError):
        read_regression("copper", "snap-v1", model="legacy", override=data_dir)
    assert read_regression("btc", "snap-v1", model="project", years=3, lag=1, override=data_dir)["lag"] == 1
    assert read_score_history("copper", "snap-v1", override=data_dir)["snapshots"] == []


def test_analysis_pure_functions_on_synthetic_series():
    start = date(2024, 1, 1)
    dates = [(start + timedelta(days=i)).isoformat() for i in range(600) if (start + timedelta(days=i)).weekday() < 5]
    def make_pts(base: float, slope: float, amp: float, period: float):
        return [{"time": d, "value": round(base + i * slope + amp * math.sin(i / period), 4)} for i, d in enumerate(dates)]

    series_map = {
        "gold_price": {"unit": "USD/oz", "frequency": "일간", "points": make_pts(2000.0, 1.5, 25.0, 5.0)},
        "real_yield_10y": {"unit": "%", "frequency": "일간", "points": make_pts(2.0, -0.001, 0.12, 7.0)},
        "dollar_index": {"unit": "지수", "frequency": "일간", "points": make_pts(120.0, 0.01, 1.2, 11.0)},
        "vix": {"unit": "지수", "frequency": "일간", "points": make_pts(18.0, 0.0, 2.5, 13.0)},
    }
    legacy_reg = build_legacy_gold_regression(series_map)
    assert legacy_reg["status"] == "ready"
    assert legacy_reg["model"]["n"] > 100

    gold_corr = build_gold_correlations(
        series_map,
        {"seriesKeys": {"real": "real_yield_10y", "gold": "gold_price"}, "edges": [{"source": "real", "target": "gold"}]},
    )
    assert gold_corr["pairs"][0]["n"] > 100

    # Four-axis unavailable when fewer than 12 monthly reference points.
    four = build_four_axis_gold_regression(series_map, [{"as_of": "2024-06-28", "axis_contributions": {}}], years=1)
    assert four["status"] == "unavailable"

    # Generic regression and scoring on synthetic drivers.
    gen_corr = build_generic_correlations(series_map, {"nodes": [], "edges": []}, [{"key": "gold_price", "group": "target"}])
    assert len(gen_corr["pairs"]) >= 1
    gen_reg = build_generic_regression(
        series_map,
        {"scoring": {"regression": {"targetKey": "gold_price", "driverKeys": ["real_yield_10y", "dollar_index"]}}},
        [{"key": "gold_price", "name": "Gold"}, {"key": "real_yield_10y", "name": "RY"}, {"key": "dollar_index", "name": "DXY"}],
        years=1,
        lag=1,
    )
    assert gen_reg["status"] == "ready"
    assert gen_reg["lag"] == 1
    assert score_signal(1.2) == "strong_bullish"
    assert score_signal(0.0) == "neutral"
    scores = compute_project_scores(
        series_map,
        {"composite": {"requiredKeys": ["missing_axis"], "weights": {"a": 1.0}}},
    )
    assert scores["composite"]["score"] is None
    assert "missing_axis" in scores["composite"]["missing"]
