"""API contract tests for GET /research-canvas/data/derived-series."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from domains.research_canvas import derived_series
from server.research_canvas.router import router


def test_derived_series_api_returns_standardized_payload_and_validates_bounds(monkeypatch):
    def fake_obs(code, _start):
        if code == "BOGZ1LM883164105Q":
            return [
                {"date": f"{year}-{month:02d}-01", "value": 40_000_000.0 + i * 1_500_000.0}
                for i, (year, month) in enumerate(
                    [(y, m) for y in (2023, 2024, 2025) for m in (1, 4, 7, 10)]
                )
            ]
        return [
            {"date": f"{year}-{month:02d}-01", "value": 25_000.0 + i * 300.0}
            for i, (year, month) in enumerate(
                [(y, m) for y in (2023, 2024, 2025) for m in (1, 4, 7, 10)]
            )
        ]

    monkeypatch.setattr(derived_series, "read_fred_observations", fake_obs)
    app = FastAPI()
    app.include_router(router, prefix="/research-canvas/data")
    with TestClient(app) as client:
        ok = client.get(
            "/research-canvas/data/derived-series",
            params={
                "numerator_provider": "fred",
                "numerator_id": "BOGZ1LM883164105Q",
                "denominator_provider": "fred",
                "denominator_id": "GDP",
                "operation": "percent_ratio",
                "frequency": "quarterly",
                "lookback_years": 5,
                "standardization": "full_sample_zscore",
            },
        )
        assert ok.status_code == 200
        assert ok.headers["cache-control"] == "no-store"
        body = ok.json()
        assert body["status"] == "ready"
        assert body["unit"] == "%"
        assert body["fieldUnits"]["zScore"] == "σ"
        assert body["observationCount"] == 12

        bad_lookback = client.get(
            "/research-canvas/data/derived-series",
            params={
                "numerator_id": "GDP",
                "operation": "level",
                "lookback_years": 61,
            },
        )
        assert bad_lookback.status_code == 422
        assert bad_lookback.json()["detail"][0]["loc"] == ["query", "lookback_years"]

        missing_den = client.get(
            "/research-canvas/data/derived-series",
            params={"numerator_id": "BOGZ1LM883164105Q", "operation": "percent_ratio"},
        )
        assert missing_den.status_code == 422
