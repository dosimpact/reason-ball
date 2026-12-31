"""HTTP contract tests for /trackers/v1 read-only endpoints."""
from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/domains/trackers"))

from test_snapshot_and_analysis import make_synthetic_snapshot

from domains.trackers.snapshot import publish_snapshot
from server.server import app


def test_trackers_api_unconfigured_returns_503_without_breaking_health(monkeypatch):
    monkeypatch.delenv("TRACKERS_DATA_DIR", raising=False)
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    resp = client.get("/trackers/v1/projects")
    assert resp.status_code == 503
    assert resp.headers["cache-control"] == "private, no-store"


def test_trackers_api_full_read_contract_and_readonly(tmp_path: Path, monkeypatch):
    data_dir = tmp_path / "published"
    snap = make_synthetic_snapshot(tmp_path / "build", "snap-api-1", gold_price=2750.0)
    publish_snapshot(snap, data_dir)
    monkeypatch.setenv("TRACKERS_DATA_DIR", str(data_dir))
    client = TestClient(app)

    projects = client.get("/trackers/v1/projects")
    assert projects.status_code == 200
    assert projects.headers["cache-control"] == "private, no-store"
    sid = projects.json()["snapshotId"]
    assert sid == "snap-api-1"

    assert client.get(f"/trackers/v1/projects/gold?snapshotId={sid}").status_code == 200
    assert client.get("/trackers/v1/projects/gold?snapshotId=missing-snap").status_code == 404
    assert client.get(f"/trackers/v1/projects/unknown?snapshotId={sid}").status_code == 404
    assert client.get("/trackers/v1/projects/gold").status_code == 422

    csv_resp = client.get(f"/trackers/v1/projects/gold/history?snapshotId={sid}")
    assert csv_resp.status_code == 200
    assert csv_resp.headers["content-type"].startswith("text/csv")
    assert "2750.0" in csv_resp.text
    assert client.get(f"/trackers/v1/projects/copper/history?snapshotId={sid}").status_code == 404

    assert client.get(f"/trackers/v1/projects/gold/regression?snapshotId={sid}&model=four-axis&years=1&lag=1").status_code == 422
    assert client.get(f"/trackers/v1/projects/gold/regression?snapshotId={sid}&model=legacy&years=3").status_code == 422
    assert client.get(f"/trackers/v1/projects/gold/regression?snapshotId={sid}&model=legacy").status_code == 200
    assert client.get(f"/trackers/v1/projects/btc/regression?snapshotId={sid}&model=project&years=3&lag=1").status_code == 200
    assert client.get(f"/trackers/v1/projects/btc/model-comparison?snapshotId={sid}").status_code == 200
    assert client.get(f"/trackers/v1/projects/copper/model-comparison?snapshotId={sid}").status_code == 404

    # No mutation/refresh routes exist.
    assert client.post("/trackers/v1/refresh").status_code in (404, 405)
    assert client.post("/trackers/v1/projects/gold/refresh").status_code in (404, 405)
