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
