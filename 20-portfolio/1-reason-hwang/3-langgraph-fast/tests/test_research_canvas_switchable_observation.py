import json
from copy import deepcopy
from types import SimpleNamespace

import pytest

from graph.primary_graphs.research_canvas_agent.node.openui.panels.switchable_observation import (
    comparison_available,
    merge_comparison_panels,
    switchable_observation,
)
from graph.primary_graphs.research_canvas_agent.node.openui.program import (
    reachable_statements,
    statements,
)
from graph.primary_graphs.research_canvas_agent.schemas import PanelPlan


def comparison_fixture(tool="observed_series"):
    observations = {
        metal: {
            "tool": tool,
            "args": {"metal": metal},
            "payload": {
                "status": "ready",
                "unit": "contracts",
                "source": "CFTC · Disaggregated Futures Only",
                "sourceUrl": f"https://example.com/{metal}",
                "asOf": f"2026-11-{day}",
                "rows": [
                    {"date": "2026-11-01", "Managed Money": amount, "ignored": 1234},
                    {"date": f"2026-11-{day}", "Managed Money": amount + delta},
                ],
                "changes": [{"category": "Managed Money", "변화": delta}],
            },
        }
        for metal, day, amount, delta in (
            ("gold", 10, 100, 25),
            ("silver", 11, 200, -51),
            ("copper", 12, 300, 72),
        )
    }
    panel = SimpleNamespace(
        observation_ids=list(observations),
        dataset="rows",
        category="date",
        value_fields=["Managed Money"],
        change_fields=["변화"],
        change_category="category",
        change_plot="table",
        plot="line",
    )
    return observations, panel


def test_selection_shares_observed_chart_table_and_provenance():
    observations, panel = comparison_fixture()
    declarations = statements("\n".join(switchable_observation("metals", observations, panel)))
    view = declarations["metals_comparison"]
    assert comparison_available(observations, panel)
    assert declarations["$metals_selection"].endswith('"option1"')
    assert declarations["metals_active"] == "metals_active = metals_variants[$metals_selection]"
    assert 'Select($metals_selection,' in view
    assert 'Chart("line",metals_active.rows,"date",["Managed Money"])' in view
    assert 'Table(["category", "변화"],metals_active.changes)' in view
    assert "Caption(metals_active.caption)" in view
    assert "Markdown(metals_active.links)" in view
    assert set(reachable_statements(declarations, "metals_comparison")) == set(declarations)
    data = json.loads(declarations["metals_variants"].partition(" = ")[2])
    silver = data["option2"]
    assert silver["rows"][-1] == {"date": "2026-11-11", "Managed Money": 149}
    assert silver["changes"] == [["Managed Money", -51]]
    assert "2026-11-11" in silver["caption"]
    assert "(https://example.com/silver)" in silver["links"]


@pytest.mark.parametrize("alteration", ["missing", "invalid_number", "unit", "empty_changes", "other_tool"])
def test_incompatible_observations_do_not_make_a_comparison(alteration):
    observations, panel = comparison_fixture()
    observations = deepcopy(observations)
    if alteration == "missing":
        del observations["silver"]
    elif alteration == "invalid_number":
        observations["silver"]["payload"]["rows"][0]["Managed Money"] = float("nan")
    elif alteration == "unit":
        observations["silver"]["payload"]["unit"] = "percent"
    elif alteration == "empty_changes":
        observations["silver"]["payload"]["changes"] = []
    else:
        observations["silver"]["tool"] = "another_source"
    assert not comparison_available(observations, panel)
    assert switchable_observation("metals", observations, panel) == [
        'metals_comparison = Text("함께 비교할 관측값을 확인할 수 없습니다.")'
    ]


def test_merge_and_query_cftc_comparison():
    observations, _ = comparison_fixture("futures_positioning")
    rows = PanelPlan(
        type="comparison", title="Weekly net positions", dataset="rows", plot="line",
        observation_ids=["gold", "silver", "copper"], category="date",
        value_fields=["Managed Money"],
    )
    changes = PanelPlan(
        type="comparison", title="Changes in net positions", dataset="changes", plot="bar",
        observation_ids=["copper", "silver", "gold"], category="category",
        value_fields=["변화"],
    )
    unrelated = changes.model_copy(update={"observation_ids": ["gold", "silver"]})

    merged, remaining = merge_comparison_panels([changes, rows, unrelated], observations)
    assert remaining is unrelated
    assert merged.observation_ids == rows.observation_ids
    assert merged.change_plot == "bar"
    declarations = statements("\n".join(switchable_observation("metals", observations, merged)))
    view = declarations["metals_comparison"]
    assert declarations["$metals_selection"].endswith('"gold"')
    assert 'Query("research_canvas_positions",{metal:$metals_selection}' in declarations["metals_positions"]
    assert 'Chart("line",metals_positions.rows,"date",["Managed Money"])' in view
    assert 'Chart("bar",metals_positions.changes,"category",["변화"])' in view
    assert 'Table(["category", "변화"],@Each(metals_positions.changes,' in view
    assert 'Action([@Run(metals_positions)])' in view
    assert "2026-11-10" not in view


def test_explicit_switch_reconciles_partial_comparisons_using_provider_columns():
    from graph.primary_graphs.research_canvas_agent.node.plan_views import (
        reconcile_views,
    )

    observations, _ = comparison_fixture("futures_positioning")
    for item in observations.values():
        item["payload"]["comparisonBasis"] = {
            "rows": {"category": "date", "values": ["Managed Money"]},
            "changes": {"category": "category", "values": ["변화"]},
        }
    plans = [PanelPlan(type="comparison", title="비교", observation_ids=["gold", metal],
                       category="wrong", value_fields=["unknown"])
             for metal in ("silver", "copper")]
    result, = reconcile_views("금속을 전환하며 순포지션과 주간 변화", plans, observations)
    assert result.observation_ids == ["gold", "silver", "copper"]
    assert comparison_available(observations, result)
    assert result.change_fields == ["변화"]
