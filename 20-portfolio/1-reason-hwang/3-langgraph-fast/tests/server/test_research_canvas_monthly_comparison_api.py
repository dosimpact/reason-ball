from datetime import date

import pytest
from fastapi.testclient import TestClient

from domains.research_canvas import monthly_comparison
from domains.research_canvas.data import ResearchCanvasDataError
from graph.primary_graphs.research_canvas_agent.tools.research.monthly_comparison import (
    compare_monthly_series,
)
from server.technical_analysis.app import app

PATH = "/research-canvas/data/fred-monthly-comparison"


@pytest.fixture
def observations(monkeypatch):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls(2025, 4, 2)

    data = {
        "DGS10": [
            {"date": "2025-02-10", "value": 3.0},
            {"date": "2025-02-20", "value": 5.0},
            {"date": "2025-03-12", "value": 6.0},
            {"date": "2025-04-01", "value": 9.0},
        ],
        "FEDFUNDS": [
            {"date": "2025-02-01", "value": 2.0},
            {"date": "2025-03-01", "value": 4.0},
            {"date": "2025-04-01", "value": 6.0},
        ],
    }

    def read(series, start):
        assert start <= date(2025, 2, 1)
        return data[series]

    monkeypatch.setattr(monthly_comparison, "date", FixedDate)
    monkeypatch.setattr(monthly_comparison, "read_fred_observations", read)
    return data


@pytest.mark.asyncio
async def test_api_and_research_tool_use_the_same_completed_months_and_sources(
    observations,
):
    request = {
        "series_ids": ["DGS10", "FEDFUNDS"],
        "months": 2,
        "transform": "index_100",
    }
    investigated = await compare_monthly_series.ainvoke(request)
    with TestClient(app) as client:
        response = client.get(PATH, params=request)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        result = response.json()
        assert result == investigated
        assert result["asOf"] == "2025-03"
        assert result["fieldUnits"] == dict.fromkeys(
            ["DGS10", "FEDFUNDS"], "기준월=100"
        )
        assert result["sources"] == [
            {"id": code, "url": f"https://fred.stlouisfed.org/series/{code}"}
            for code in ("DGS10", "FEDFUNDS")
        ]
        assert result["rows"] == [
            {"date": "2025-02", "DGS10": 100, "FEDFUNDS": 100},
            {"date": "2025-03", "DGS10": 150, "FEDFUNDS": 200},
        ]
        assert result["changes"][0]["DGS10 마지막 관측일"] == "2025-02-20"
        assert result["changes"][0]["DGS10 관측 수"] == 2

        observations["DGS10"][2]["value"] = 8
        refreshed = client.get(PATH, params=request).json()
        assert refreshed["rows"][-1] == {
            "date": "2025-03",
            "DGS10": 200,
            "FEDFUNDS": 200,
        }


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({}, "series_ids"),
        ({"series_ids": "../anything"}, "series_ids"),
        ({"series_ids": ["DGS10", "FEDFUNDS", "UNRATE", "CPIAUCSL"]}, "series_ids"),
        ({"series_ids": "DGS10", "months": 1}, "months"),
        ({"series_ids": "DGS10", "months": 61}, "months"),
        ({"series_ids": "DGS10", "aggregation": "median"}, "aggregation"),
        ({"series_ids": "DGS10", "transform": "quarterly"}, "transform"),
        ({"series_ids": "DGS10", "end": "2025-04-01"}, "end"),
    ],
)
def test_api_rejects_arguments_outside_the_comparison_tool_contract(
    monkeypatch, params, field
):
    monkeypatch.setattr(
        monthly_comparison,
        "read_fred_observations",
        lambda *_: pytest.fail("Invalid input performed a FRED read"),
    )
    with TestClient(app) as client:
        response = client.get(PATH, params=params)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][:2] == ["query", field]


def test_api_keeps_mixed_units_and_sources_as_reported(observations):
    observations["WALCL"] = [{"date": "2025-03-12", "value": 6973580.0}]
    with TestClient(app) as client:
        response = client.get(
            PATH, params={"series_ids": ["DGS10", "WALCL"], "months": 2}
        )
    assert response.status_code == 200
    result = response.json()
    assert result["unit"] is None
    assert result["fieldUnits"] == {"DGS10": "Percent", "WALCL": "Millions of USD"}
    assert result["asOf"] == "2025-03"


def test_api_preserves_source_unavailable_status(monkeypatch):
    def unavailable(*_):
        raise ResearchCanvasDataError("FRED unavailable")

    monkeypatch.setattr(monthly_comparison, "read_fred_observations", unavailable)
    with TestClient(app) as client:
        response = client.get(PATH, params={"series_ids": "DGS10"})
    assert response.status_code == 200
    assert response.json() == {
        "status": "source_unavailable",
        "error": "FRED unavailable",
        "sources": [{"id": "DGS10", "url": "https://fred.stlouisfed.org/series/DGS10"}],
        "rows": [],
    }
