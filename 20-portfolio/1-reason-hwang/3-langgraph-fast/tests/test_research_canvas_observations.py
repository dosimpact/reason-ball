from graph.primary_graphs.research_canvas_agent.node.openui.panels.observation_panel import (
    observation_catalog,
    observation_panel,
)
from graph.primary_graphs.research_canvas_agent.schemas import PanelPlan


def test_observation_chart_uses_selected_measurements_and_source():
    observations = {
        "observation_1": {
            "tool": "calculate_series_changes",
            "args": {"series_id": "FEDFUNDS"},
            "payload": {"asOf": "2026-11-01", "unit": "Percent",
                        "sources": [{"id": "FEDFUNDS"}],
                        "rows": [{"date": "2026-11-01", "value": 3.5}]},
        }
    }
    catalog = observation_catalog(observations)
    assert catalog["observation_1"]["fields"]["rows"] == ["date", "value"]
    plan = PanelPlan(title="정책금리", type="observation", observation_id="observation_1",
                     category="date", value_fields=["value", "invented"], plot="line")
    program = observation_panel(observations, plan)
    assert 'Chart("line"' in program and 'Disclosure(' in program
    assert 'FEDFUNDS' in program and '2026-11-01' in program and '3.5' in program
    assert "invented" not in program
    assert 'Chart(' not in observation_panel({}, plan)


def test_fred_metadata_checks_official_series_identity_and_units(monkeypatch):
    from domains.research_canvas import fred_series

    page = """<h1>Sample (SAMPLE123)</h1><b class="series-meta-value-units">Percent</b>
              <span class="series-meta-value-frequency">Weekly,</span>"""
    monkeypatch.setattr(fred_series, "read_source", lambda *args, **kwargs: page)
    fred_series._metadata.cache_clear()
    try:
        assert fred_series.resolve_series("SAMPLE123")["unit"] == "Percent"
        assert fred_series.resolve_series("SAMPLE123")["frequency"] == "Weekly"
        assert fred_series.resolve_series("UNKNOWN") == {}
        assert fred_series.resolve_series("../other") == {}
    finally:
        fred_series._metadata.cache_clear()


def test_monthly_checklist_uses_custom_criteria_and_updates_same_period():
    from graph.primary_graphs.research_canvas_agent.node.openui.panels.checklist_panel import (
        monthly_checklist,
    )

    program = "\n".join(monthly_checklist("energy", ["수요", "운송비"], "oil"))
    assert "@Take(oil.rows,-24)" in program
    assert '"수요"' in program and '"운송비"' in program
    assert '@Append(@Filter($energy_history,"month","!=",energy_selected)' in program
    assert 'v0:$energy_choice0,v1:$energy_choice1' in program
    assert 'energy_ready == false' in program
    assert PanelPlan(type="visual", title="산업 지도", data_source="fred").query(None) is None
