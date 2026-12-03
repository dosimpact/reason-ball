from graph.primary_graphs.research_canvas_agent.node.openui.panels.index_change_panel import (
    index_change_panel,
)


def test_card_has_independent_observation_month_and_chart_requires_all_values():
    payload = {
        "latest": [
            {"seriesId": "A", "title": "A", "date": "2026-09-01", "yearOverYear": 2.3},
            {"seriesId": "B", "title": "B", "date": "2026-08-01", "monthOverMonth": 0.12},
        ],
        "rows": [{"date": "2026-08", "A": 2, "B": 3}, {"date": "2026-09", "A": 2.3}],
        "changes": [],
        "sources": [{"id": "A", "url": "https://fred.stlouisfed.org/series/A"}],
        "errors": {"C": "unavailable"},
    }
    lines = index_change_panel("panel", payload)
    assert lines[0] == '$panel_measure = "yoy"'
    cards = "\n".join(line for line in lines if " = Card(" in line)
    assert "관측월 2026-09" in cards and "관측월 2026-08" in cards
    assert '자료 없음' in cards and '0.12%' in cards
    chart = next(line for line in lines if line.startswith("panel_rows = "))
    assert "2026-08" in chart and "2026-09" not in chart
    assert '조회하지 못한 지표: C' in lines[-1]
    assert index_change_panel("panel", payload, "changes")[0] == '$panel_measure = "mom"'
