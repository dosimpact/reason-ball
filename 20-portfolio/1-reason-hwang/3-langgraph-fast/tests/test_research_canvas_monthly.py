from datetime import date

from graph.primary_graphs.research_canvas_agent.monthly_comparison import aligned_months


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
