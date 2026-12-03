import pytest

from graph.primary_graphs.research_canvas_agent.node.openui.program import statements
from graph.primary_graphs.research_canvas_agent.node.turn_execution import (
    _visible_query,
)
from graph.primary_graphs.research_canvas_agent.schemas import PriceQuery


@pytest.mark.parametrize(
    ("period", "binding", "count", "interval"),
    [("3m", "$period", 63, "1d"), ("1y", "$period", 52, "1wk"), ("1y", "$panel_period", 24, "1d")],
)
def test_price_grounding_uses_the_shared_period_only_for_linked_queries(
    period, binding, count, interval,
):
    arguments = f'ticker:$ticker,count:{binding},interval:"1d"'
    if binding == "$period":
        arguments = f'interval:"1d",ticker:$ticker,count:{binding}'
    parts = statements(f'price = Query("technical_analysis_chart",{{{arguments}}},{{bars:[]}})')
    result = _visible_query(
        PriceQuery(ticker="AAPL"), parts,
        {"$ticker": "NVDA", binding: "24", "$researchCanvasPeriod": period},
    )
    assert result == PriceQuery(ticker="NVDA", count=count, interval=interval)
