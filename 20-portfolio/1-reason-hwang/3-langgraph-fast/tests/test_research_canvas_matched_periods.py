from datetime import date

from graph.primary_graphs.research_canvas_agent.node.research_response import (
    source_refresh_summary,
)
from graph.primary_graphs.research_canvas_agent.tools.research.conditional_returns import (
    monthly_return_rows,
)
from graph.primary_graphs.research_canvas_agent.tools.research.liquidity_comparison import (
    matched_changes,
)


def test_monthly_returns_take_common_trade_date_and_exclude_unfinished_months():
    days = [date(2025, 12, 30), date(2026, 1, 30), date(2026, 2, 27), date(2026, 3, 2)]
    left = dict(zip(days, [10, 11, 9, 10], strict=True))
    right = dict(zip(days, [10, 12, 11, 12], strict=True))
    left[date(2026, 1, 31)] = 100
    values = [
        {"date": day.isoformat(), "value": n}
        for day, n in zip(days, [1, 2, 1, 3], strict=True)
    ]
    rows = monthly_return_rows(left, right, values, date(2026, 3, 1), 6)
    assert [row["date"] for row in rows] == ["2026-01", "2026-02"]
    assert rows[0]["가격 관측일"] == "2026-01-30"
    assert rows[0]["상대성과 (%p)"] == -10


def test_quarter_comparison_keeps_last_observation_and_does_not_bridge_a_missing_quarter():
    levels = [
        {"date": day, "순유동성": n}
        for day, n in [
            ("2025-03-26", 10),
            ("2025-06-18", 13),
            ("2025-06-25", 14),
            ("2025-12-31", 20),
        ]
    ]
    others = {
        2025 * 4 + i: {"date": f"2025-Q{i + 1}", "value": n}
        for i, n in [(0, 20), (1, 17), (3, 21)]
    }
    rows, changes = matched_changes(levels, others, True, 4)
    assert rows[1]["순유동성 관측일"] == "2025-06-25"
    assert len(changes) == 1
    assert (changes[0]["미국 순유동성 증감"], changes[0]["비교 잔액 증감"]) == (4, -3)


def test_refresh_distinguishes_provider_stamps_from_analysis_dates():
    obs = {
        "x": {
            "payload": {
                "sourceDates": {"WALCL": "2026-11-18", "RRPONTSYD": "2026-11-24"}
            }
        }
    }
    summary = source_refresh_summary(
        'Caption("WALCL=2026-11-18, RRPONTSYD=2026-11-23")', obs
    )
    assert "RRPONTSYD 2026-11-23 → 2026-11-24" in summary
    assert "판정할 수 없는" in source_refresh_summary("2026-11-18", obs)
