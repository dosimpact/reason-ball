from datetime import date
from decimal import Decimal

from domains.research_canvas.kospi import (
    DailyRange,
    _annual_drawdown,
    parse_daily_ranges,
)


def test_annual_drawdown_excludes_same_day_range_and_resets_at_year_boundary():
    bars = [
        DailyRange(date(2025, 12, 31), Decimal(600), Decimal(500)),
        DailyRange(date(2026, 1, 2), Decimal(120), Decimal(115)),
        DailyRange(date(2026, 1, 5), Decimal(140), Decimal(80)),
        DailyRange(date(2026, 1, 6), Decimal(150), Decimal(100)),
    ]

    assert _annual_drawdown(bars[:1], 2026) is None
    result = _annual_drawdown(bars[1:], 2026)
    assert result is not None
    assert result["peakDate"] == "2026-01-02"
    assert result["troughDate"] == "2026-01-05"
    assert result["drawdownPct"] == -33.33
    assert result["period"] == "2026 YTD"
    assert result["days"] == 3
    assert result["sessions"] == 1


def test_parse_omits_today_and_reports_provider_rows_missing_high_and_low():
    source = """[['date', 'open', 'high', 'low', 'close'],
        ['20261125', 90, 100, 80, 90],
        ['20261124', 90, 95, 80, 90],
        ['20070302', 0, 0, 0, 1414.47],
        ['19900104', 900, 933.24, 911.21, 928.82]]"""
    rows, missing = parse_daily_ranges(source, date(2026, 11, 25))

    assert [row.day.isoformat() for row in rows] == ["1990-01-04", "2026-11-24"]
    assert missing == ["2007-03-02"]


def test_annual_return_uses_close_and_reports_zero_drawdown_for_increasing_year():
    bars = [
        DailyRange(date(2024, 1, 2), Decimal(105), Decimal(99), Decimal(100)),
        DailyRange(date(2024, 12, 30), Decimal(121), Decimal(111), Decimal(120)),
    ]

    result = _annual_drawdown(bars, 2026)

    assert result["drawdownPct"] == 0
    assert result["annualReturnPct"] == 20
    assert result["peakDate"] is None
    assert result["observations"] == 2


def test_event_is_associated_by_date():
    bars = [
        DailyRange(date(2000, 1, 4), Decimal(1066), Decimal(1000), Decimal(1040)),
        DailyRange(date(2000, 10, 31), Decimal(510), Decimal(483), Decimal(500)),
    ]

    result = _annual_drawdown(bars, 2026)

    assert result["eventDate"] == "2000-07-12"
    assert result["eventUrl"] == "https://www.imf.org/external/np/loi/2000/kor/01/index.htm"


def test_kospi_panel_renders_source_bound_year_selection_and_heatmap():
    from types import SimpleNamespace

    from graph.primary_graphs.research_canvas_agent.node.openui.panels.kospi_mdd import (
        kospi_ranking_panel,
    )

    observation = {"tool": "kospi_drawdowns"}
    panel = SimpleNamespace(
        dataset="rows", plot="selection", value_fields=[], category=None, limit=None
    )
    selection_program = "\n".join(kospi_ranking_panel("result", observation, panel))

    assert 'Select($result_kospi_year' in selection_program
    assert 'row.points,row.drawdownPct' in selection_program
    assert '제외된 일봉 날짜' in selection_program
    assert '@Run(result_kospi_data)' in selection_program

    panel.plot = "heatmap"
    heatmap_program = "\n".join(kospi_ranking_panel("result", observation, panel))

    assert 'Heatmap("연도별 최대낙폭"' in heatmap_program
    assert 'result_kospi_data.heatmap' in heatmap_program
    assert kospi_ranking_panel("result", {"tool": "other_observations"}, panel) is None


def test_coverage_and_heatmap_distinguish_unavailable_insufficient_and_zero(monkeypatch):
    from domains.research_canvas import kospi

    source = """[['date', 'open', 'high', 'low', 'close'],
        ['19900104', 105, 105, 99, 100],
        ['19901228', 121, 121, 111, 120],
        ['19910103', 121, 124, 119, None],
        ['19910523', 0, 0, 0, 130]]"""
    monkeypatch.setattr(kospi, "read_source", lambda *args, **kwargs: source)

    result = kospi.read_kospi_mdd()

    assert result["firstDate"] == "1990-01-04"
    assert result["asOf"] == "1991-01-03"
    assert result["observations"] == 3
    assert result["heatmap"][1]["values"][:2] == [0.0, None]
    assert 1989 in result["unavailableYears"]
    assert result["insufficientYears"] == [1991]
    assert result["missingDates"] == ["1991-05-23"]


def test_canvas_narrative_receives_the_same_ranked_drawdowns_and_coverage_as_the_chart(monkeypatch):
    from domains.research_canvas import kospi
    from graph.primary_graphs.research_canvas_agent.node.turn_execution import _synthesis_observation

    daily = [["date", "open", "high", "low", "close"]]
    for year in range(1996, 2010):
        low = 10 if year == 1997 else 80
        daily.extend([[f"{year}0102", 100, 100, 99, 100], [f"{year}0103", 90, 92, low, 90]])
    daily.append(["20070302", 0, 0, 0, 90])
    monkeypatch.setattr(kospi, "read_source", lambda *args, **kwargs: repr(daily))
    payload = kospi.read_kospi_mdd()
    evidence = _synthesis_observation({"tool": "kospi_drawdowns", "payload": payload}, "rows")

    assert evidence["firstRow"]["year"] != 1997
    assert 1997 not in [row["year"] for row in evidence["lastRows"]]
    assert [row["period"] for row in evidence["top"]] == [row["period"] for row in payload["top"]]
    assert evidence["top"][0] == {
        "period": "1997", "peakDate": "1997-01-02", "peakHigh": 100,
        "troughDate": "1997-01-03", "troughLow": 10, "drawdownPct": -90,
    }
    assert evidence["observationCount"] == 14
    assert evidence["dailyObservationCount"] == 28
    assert evidence["missingDateCount"] == 1
    assert evidence["missingDates"] == ["2007-03-02"]
