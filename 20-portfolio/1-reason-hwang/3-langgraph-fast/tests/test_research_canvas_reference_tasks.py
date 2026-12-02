from datetime import date

import pytest

from graph.primary_graphs.research_canvas_agent.node.openui.panels.checklist_panel import (
    monthly_checklist,
)
from graph.primary_graphs.research_canvas_agent.node.plan_views import (
    monthly_index_views,
    reconcile_views,
)
from graph.primary_graphs.research_canvas_agent.schemas import PanelPlan, Plan
from graph.primary_graphs.research_canvas_agent.tools.research import macro_evidence


def test_explicit_ranking_keeps_separate_full_history():
    evidence = {"obs": {"payload": {"rankingBasis": {"measure": "loss", "category": "year", "order": "asc"}}}}
    full, top = [PanelPlan(title=title, type="observation", observation_id="obs", value_fields=["loss"])
                 for title in ("전체 연도", "하락 순위")]
    first, second = reconcile_views("전체 연도와 하락폭이 컸던 10개 연도", [full, top], evidence)
    assert first == full
    assert (second.plot, second.limit, second.sort_direction) == ("ranking", 10, "asc")


def test_share_uses_additive_observed_measure():
    payload = {"rankingBasis": {"measure": "value", "category": "asset", "order": "desc"},
               "additiveFields": {"rows": ["value"]}}
    panel = PanelPlan(title="집중도", type="observation", observation_id="obs")
    result, = reconcile_views("상위 5개 비중", [panel], {"obs": {"payload": payload}})
    assert (result.plot, result.value_fields, result.limit) == ("composition", ["value"], 5)


def test_monthly_index_plan_keeps_one_control_per_verified_group():
    observations = {
        "headline": {
            "tool": "calculate_monthly_index_changes",
            "payload": {
                "rows": [{"date": "2026-01", "CPIAUCSL": 2.6}],
                "changes": [{"date": "2026-01", "CPIAUCSL": 0.2}],
            },
        },
        "inputs": {
            "tool": "calculate_monthly_index_changes",
            "payload": {
                "changes": [{"date": "2026-01", "PPIFIS": 0.3}],
                "sources": [{"id": "PPIFIS"}],
            },
        },
    }
    plan = Plan(panels=[
        PanelPlan(title="최근 발표", type="observation", observation_id="headline", dataset="changes"),
        PanelPlan(title="전년 대비 추이", type="observation", observation_id="headline"),
        PanelPlan(title="원유 현물", type="fred", series="DCOILWTICO"),
    ])

    converted = monthly_index_views(plan, observations, PanelPlan, new_canvas=True)
    headline, oil, inputs = converted.panels
    assert (headline.observation_id, headline.dataset, headline.category, headline.plot) == (
        "headline", "changes", "date", "line",
    )
    assert oil == plan.panels[2]
    assert (inputs.observation_id, inputs.dataset, inputs.title) == ("inputs", "changes", "PPIFIS")
    assert monthly_index_views(plan, observations, PanelPlan, new_canvas=False) == plan


@pytest.mark.asyncio
async def test_market_ratio_uses_common_completed_sessions(monkeypatch):
    a, b, c = (date(2026, 11, day) for day in (2, 3, 10))
    quotes = {"AAA": {a: 1, b: 2, c: 3}, "BBB": {b: 4, c: 3}}
    monkeypatch.setattr(macro_evidence.data, "_etf", lambda symbol, _: quotes[symbol])
    result = await macro_evidence.compare_market_strength.ainvoke({"numerator": "AAA", "denominator": "BBB"})
    assert result["rows"] == [{"date": b.isoformat(), "AAA / BBB": .5}, {"date": c.isoformat(), "AAA / BBB": 1}]


def test_monthly_checklist_only_interprets_normalized_cli():
    def program(cli):
        return "\n".join(monthly_checklist("panel", ["수요"], "data", normalized_cli=cli))
    assert "장기 추세 100" in program(True)
    assert "@Take(data.rows,-12)" in program(True)
    assert "panel_monthlyChange = panel_latest.value - panel_previous.value" in program(True)
    assert '" · 전월 대비 "' in program(True)
    assert "장기 추세 100" not in program(False)
    assert "panel_monthlyChange" not in program(False)


def test_sec_single_requested_metric_reports_available_quarters():
    from graph.primary_graphs.research_canvas_agent.node.plan_views import (
        sec_metric_view,
    )

    view = sec_metric_view("AAPL의 최근 4개 공시 분기 순이익", "q")
    assert '@Take(@Filter(q.rows,"metric","==","netIncome"),4)' in view
    assert "요청한 4개 분기" in view
    assert sec_metric_view("AAPL 분기 매출과 순이익", "q") is None
