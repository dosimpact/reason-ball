from datetime import date

import pytest

from domains.research_canvas.monthly_comparison import aligned_months
from graph.primary_graphs.research_canvas_agent.tools.research import (
    monthly_comparison as comparison,
)


def test_mean_by_calendar_month_and_common_index_base():
    data = {
        "A": [{"date": "2025-01-02", "value": 1}, {"date": "2025-01-03", "value": 3},
              {"date": "2025-02-03", "value": 4}, {"date": "2025-03-01", "value": 6}],
        "B": [{"date": "2025-01-01", "value": 10}, {"date": "2025-02-01", "value": 8},
              {"date": "2025-03-02", "value": 9}],
    }
    rows, provenance = aligned_months(data, 2, "mean", "index_100", date(2025, 3, 3))
    assert rows == [{"date":"2025-01","A":100,"B":100},{"date":"2025-02","A":200,"B":80}]
    assert provenance[0]["A 마지막 관측일"] == "2025-01-03"
    assert provenance[0]["A 관측 수"] == 2


def test_yoy_skips_missing_calendar_baseline():
    data = {"A": [{"date": "2024-02-02", "value": 2}, {"date": "2025-01-01", "value": 8},
                  {"date": "2025-02-02", "value": 3}]}
    rows, _ = aligned_months(data, 2, "last", "year_over_year", date(2025, 3, 1))
    assert rows == [{"date": "2025-02", "A": 50}]


def test_mom_requires_exact_prior_month_and_excludes_current_month():
    data = {
        "A": [
            {"date": "2024-11-20", "value": 100},
            {"date": "2024-12-03", "value": 101},
            {"date": "2025-02-03", "value": 105},
            {"date": "2025-03-01", "value": 110},
        ]
    }
    rows, _ = aligned_months(data, 4, "last", "month_over_month", date(2025, 3, 15))
    assert rows == [{"date": "2024-12", "A": 1}]


@pytest.mark.asyncio
async def test_monthly_index_rates_keep_independent_latest_dates_and_missing_baselines(
    monkeypatch,
):
    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls(2025, 5, 15)

    observations = {
        "CPIAUCSL": [
            {"date": "2024-03-01", "value": 100},
            {"date": "2024-04-01", "value": 101},
            {"date": "2025-02-01", "value": 101},
            {"date": "2025-03-01", "value": 102},
            {"date": "2025-04-01", "value": 103},
            {"date": "2025-06-01", "value": 120},
        ],
        "PCEPI": [
            {"date": "2024-03-30", "value": 110},
            {"date": "2025-01-30", "value": 111},
            {"date": "2025-03-30", "value": 112},
        ],
    }

    def read(code, start):
        assert start <= date(2024, 3, 1)
        if code == "PPIFIS":
            raise comparison.ResearchCanvasDataError("FRED unavailable")
        return observations[code]

    monkeypatch.setattr(comparison, "date", FixedDate)
    monkeypatch.setattr(comparison, "read_fred_observations", read)
    result = await comparison.calculate_monthly_index_changes.ainvoke(
        {"series_ids": ["CPIAUCSL", "PCEPI", "PPIFIS"], "months": 2}
    )

    assert result["status"] == "ready"
    assert result["asOf"] == "2025-04"
    assert result["rows"] == [
        {"date": "2025-03", "CPIAUCSL": 2, "PCEPI": 1.81818},
        {"date": "2025-04", "CPIAUCSL": 1.9802},
    ]
    assert result["changes"] == [
        {"date": "2025-03", "CPIAUCSL": 0.9901},
        {"date": "2025-04", "CPIAUCSL": 0.98039},
    ]
    cpi, pce = result["latest"]
    assert cpi["date"] == "2025-04-01"
    assert cpi["previousDate"] == "2025-03-01"
    assert cpi["previousYearOverYear"] == 2
    assert cpi["previousMonthOverMonth"] == 0.9901
    assert pce["date"] == "2025-03-30"
    assert pce["monthOverMonth"] is None
    assert pce["previousDate"] is None
    assert result["errors"] == {"PPIFIS": "FRED unavailable"}
    assert result["sources"][0]["url"].endswith("/CPIAUCSL")


@pytest.mark.asyncio
async def test_monthly_index_rates_reject_non_price_index_series(monkeypatch):
    monkeypatch.setattr(
        comparison,
        "resolve_series",
        lambda _: {"frequency": "Monthly", "unit": "Index", "title": "Consumer Sentiment"},
    )
    codes = ["STLPPM", "UMCSENT", "PPCDFSA066MSFRBPHI"]
    result = await comparison.calculate_monthly_index_changes.ainvoke({"series_ids": codes})
    assert result["status"] == "source_unavailable"
    assert result["rows"] == result["changes"] == result["latest"] == []
    assert set(result["errors"]) == set(codes)


@pytest.mark.asyncio
async def test_monthly_index_rates_report_missing_observations(monkeypatch):
    monkeypatch.setattr(comparison, "read_fred_observations", lambda *_: [])
    result = await comparison.calculate_monthly_index_changes.ainvoke({"series_ids": ["PCEPI"]})
    assert result["status"] == "source_unavailable"
    assert "PCEPI" in result["errors"]
