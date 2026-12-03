from graph.primary_graphs.research_canvas_agent.tools.research.monthly_phase import (
    monthly_phase_rows,
)


def test_monthly_threshold_distinguishes_regimes_gaps_and_equality():
    rows = monthly_phase_rows(
        [
            {"date": "2025-01-01", "value": 97.0},
            {"date": "2025-02-01", "value": 98.0},
            {"date": "2025-03-01", "value": 101.0},
            {"date": "2025-04-01", "value": 100.5},
            {"date": "2025-05-01", "value": 99.0},
            {"date": "2025-06-01", "value": 100.0},
            {"date": "2025-07-01", "value": None},
            {"date": "2025-08-01", "value": 98.0},
            {"date": "2025-09-01", "value": 98.0},
        ],
        100.0,
    )

    assert [row["phase"] for row in rows] == [
        "전월 자료 없음", "회복", "확장", "둔화", "위축", "경계",
        "전월 자료 없음", "경계",
    ]
    assert rows[3]["benchmark"] == 100
    assert rows[3]["distance"] == 0.5
    assert rows[3]["previousDate"] == "2025-03-01"
    assert rows[3]["change"] == -0.5
    assert rows[-2]["previousValue"] is None
