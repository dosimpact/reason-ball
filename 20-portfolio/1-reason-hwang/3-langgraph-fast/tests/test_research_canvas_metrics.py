from datetime import date

import pytest

from graph.agents.research_canvas_agent.tools.research import (
    research_metrics as metrics,
)


@pytest.mark.asyncio
async def test_fred_change_uses_latest_available_baseline_without_lookahead(monkeypatch):
    monkeypatch.setattr(
        metrics,
        "read_fred_observations",
        lambda *_: [
            {"date": "2025-04-01", "value": 100},
            {"date": "2025-04-03", "value": 110},
            {"date": "2025-04-07", "value": 120},
            {"date": "2025-04-08", "value": 1000},
        ],
    )
    options = {"series_id": "cpiaucsl", "comparison_days": 5, "through": "2025-04-07"}
    result = await metrics.calculate_series_changes.ainvoke({**options, "max_lag_days": 1})
    assert result["status"] == "ready"
    assert result["asOf"] == "2025-04-07"
    assert result["sources"][0]["id"] == "CPIAUCSL"
    assert result["changes"] == [
        {
            "date": "2025-04-07",
            "baselineDate": "2025-04-01",
            "baselineValue": 100,
            "value": 120,
            "absoluteChange": 20,
            "percentChange": 20,
        }
    ]
    exact = await metrics.calculate_series_changes.ainvoke({**options, "max_lag_days": 0})
    assert exact["changes"] == []


@pytest.mark.asyncio
async def test_net_liquidity_returns_signed_weekly_contributions(monkeypatch):
    first, second = date(2025, 4, 2), date(2025, 4, 9)
    series = {
        "WALCL": {first: 6_000_000, second: 6_001_000},
        "WDTGAL": {first: 800_000, second: 800_500},
        "RRPONTSYD": {date(2025, 4, 1): 3, second: 2},
    }
    monkeypatch.setattr(metrics.liquidity, "_fred", lambda code, *_: series[code])
    evidence = await metrics.calculate_usd_net_liquidity.ainvoke({"through": "2025-04-09"})

    assert evidence["rows"][0]["rrpDate"] == "2025-04-01"
    assert evidence["unit"] == "Billions of USD"
    assert evidence["changes"] == [
        {"date": "2025-04-09", "Fed": 1, "TGA": -0.5, "RRP": 1, "순유동성 변화": 1.5,
         "Fed 자산 증감": 1, "TGA 잔액 증감": .5, "RRP 잔액 증감": -1}
    ]


@pytest.mark.asyncio
async def test_offshore_credit_uses_completed_quarters_and_exact_periods(monkeypatch):
    observations = [
        {"date": period, "USD 신용 잔액": balance}
        for period, balance in (
            ("2024-Q1", 12_000),
            ("2024-Q3", 12_500),
            ("2025-Q1", 13_000),
            ("2025-Q2", 14_000),
        )
    ]
    monkeypatch.setattr(metrics.liquidity, "_bis", lambda _: observations)
    result = await metrics.read_offshore_usd_credit.ainvoke({"through": "2025-06-15"})

    assert result["asOf"] == "2025-Q1"
    assert result["sources"][0]["id"] == "BIS-GLI-E2.1"
    assert len(result["changes"]) == 1
    assert result["changes"][0]["baselineDate"] == "2024-Q1"
    assert result["changes"][0]["absoluteChange"] == 1000


@pytest.mark.asyncio
async def test_failed_fred_source_has_no_claimable_observations(monkeypatch):
    def unavailable(*_):
        raise metrics.ResearchCanvasDataError("FRED unavailable")

    monkeypatch.setattr(metrics, "read_fred_observations", unavailable)
    evidence = await metrics.calculate_series_changes.ainvoke(
        {"series_id": "CPIAUCSL", "comparison_days": 30}
    )

    assert evidence["status"] == "source_unavailable"
    assert evidence["rows"] == []
    assert evidence["asOf"] is None
    assert evidence["error"] == "FRED unavailable"


@pytest.mark.asyncio
async def test_fred_year_over_year_matches_same_calendar_date(monkeypatch):
    observations = [
        {"date": "2025-09-01", "value": 100},
        {"date": "2025-10-01", "value": 105},
        {"date": "2026-10-01", "value": 110},
    ]
    monkeypatch.setattr(metrics, "read_fred_observations", lambda *_: observations)
    args = {"series_id": "CPIAUCSL", "year_over_year": True, "through": "2026-10-01"}
    evidence = await metrics.calculate_series_changes.ainvoke(args)
    assert evidence["changes"][0]["baselineDate"] == "2025-10-01"

    observations.pop(1)
    evidence = await metrics.calculate_series_changes.ainvoke(args)
    assert evidence["changes"] == []


@pytest.mark.asyncio
async def test_volume_profile_follows_workbook_volume_bin_semantics():
    prices = [(10, 20), (10, 50), (20, 80), (30, 50), (40, 120), (50, 150), (60, 3), (35, 0)]

    async def read(query):
        assert (query.ticker, query.interval, query.count) == ("AAPL", "1wk", 52)
        return {
            "source": "Yahoo Finance",
            "source_url": "https://finance.yahoo.com/quote/AAPL/history/",
            "currency": "USD",
            "bars": [
                {"time": f"2026-10-{idx:02}", "high": price, "low": price, "close": price, "volume": volume}
                for idx, (price, volume) in enumerate(prices, start=1)
            ],
        }

    measure = metrics.volume_profile_tool(read)
    evidence = await measure.ainvoke({"ticker": "aapl", "interval": "1wk", "count": 52})
    assert evidence["status"] == "ready"
    assert evidence["asOf"] == "2026-10-08"
    assert evidence["latestClose"] == 35
    assert evidence["observationCount"] == 8
    assert evidence["sources"][0]["id"] == "AAPL-OHLCV"
    assert [(row["kind"], row["price"], row["volume"]) for row in evidence["rows"]] == [
        ("support", 20, 80), ("support", 10, 70),
        ("resistance", 50, 150), ("resistance", 40, 120),
    ]

    prices[:] = [(10, 20), (10, 30)]
    flat = await measure.ainvoke({"ticker": "AAPL", "interval": "1wk", "count": 52})
    assert flat["status"] == "no_data"
    assert flat["rows"] == []


@pytest.mark.asyncio
async def test_thirteen_week_window_includes_baseline_but_excludes_prior_change(monkeypatch):
    from datetime import timedelta
    last = date(2025, 4, 9)
    data = {last - timedelta(weeks=i): 10000 - i for i in range(16)}
    monkeypatch.setattr(metrics.liquidity, "_fred", lambda *_: data)
    result = await metrics.calculate_usd_net_liquidity.ainvoke({"through": last.isoformat(), "lookback_weeks": 13})
    assert len(result["rows"]) == 14
    assert len(result["changes"]) == 13
    assert result["rows"][0]["date"] == "2025-01-08"
    assert result["changes"][0]["date"] == "2025-01-15"
    assert result["horizons"][1]["시작일"] == result["rows"][0]["date"]
