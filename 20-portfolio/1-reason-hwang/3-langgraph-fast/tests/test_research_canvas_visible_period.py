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


@pytest.mark.parametrize(
    ("fields", "count", "ticker"),
    [
        ('interval:"1d","count":$panel_period,ticker:$panel_ticker', 120, "MSFT"),
        ('count:120, ticker:"NVDA", interval:"1d"', 120, "NVDA"),
        ('ticker:"AAPL"', 120, "AAPL"),
    ],
)
def test_visible_chart_uses_query_arguments_and_connector_defaults(fields, count, ticker):
    parts = statements(
        f'price = Query("technical_analysis_chart",{{{fields}}},{{bars:[]}})\n'
        '$panel_period = "60"\n$panel_ticker = "AAPL"'
    )
    stale = PriceQuery(ticker="AAPL", count=60)
    assert _visible_query(stale, parts, {"$panel_period": "120", "$panel_ticker": "MSFT"}) == PriceQuery(
        ticker=ticker, count=count,
    )


def test_unsupported_query_expression_does_not_fall_back_to_a_stale_window():
    parts = statements('price = Query("technical_analysis_chart",{ticker:"AAPL",count:60*2},{bars:[]})')
    stale = PriceQuery(ticker="AAPL", count=60)
    current = PriceQuery(ticker="AAPL", count=120)
    assert _visible_query(stale, parts, {}) is None
    assert _visible_query(stale, parts, {}, current) == current


@pytest.mark.parametrize("metadata", [None, {"type": "price", "ticker": "AAPL", "count": 60}])
def test_draft_carries_only_evidence_for_the_current_selected_chart(metadata):
    from graph.primary_graphs.research_canvas_agent.node.turn_execution import _draft_request

    program = (
        'root = Row([panel,private],8)\n'
        'panel = FinancialChartPlot(price)\n'
        'price = Query("technical_analysis_chart",{interval:"1d",count:$local_period,ticker:$local_ticker},{bars:[]})\n'
        '$local_period = "60"\n$local_ticker = "AAPL"\n'
        'private = FinancialChartPlot(other)\n'
        'other = Query("technical_analysis_chart",{ticker:$ticker,count:52,interval:"1wk"},{bars:[]})\n'
        '$ticker = "NVDA"'
    )
    layout = {"x": 0, "y": 0, "w": 24, "h": 4}
    evidence = {"symbol": "MSFT", "interval": "1d", "barCount": 120, "firstBar": {"time": "2026-06-01"}}
    request = _draft_request(
        {"question": "선택한 차트 범위는?", "selectedIds": ["panel"], "canvas": [{
            "id": "panel", "title": "선택", "statement": "panel", "queryIsCurrent": True,
            "query": {"type": "price", "ticker": "MSFT", "count": 120},
            "evidence": [
                {"tool": "technical_analysis_chart", "data": evidence},
                {"tool": "technical_analysis_chart", "data": {**evidence, "symbol": "NVDA", "interval": "1wk"}},
            ],
        }]},
        {"ticker": "NVDA", "program": program, "conversation": [], "state": {
            "$local_ticker": "MSFT", "$local_period": {"value": "120"}, "$researchCanvasPeriod": "1y",
        }, "blocks": [
            {"id": "panel", "declaration": "panel", "title": "선택", "linked": False, "query": metadata, "layout": layout},
            {"id": "private", "declaration": "private", "title": "다른 차트", "layout": layout},
        ]},
    )
    chart, sibling = request.canvas
    assert chart.query == PriceQuery(ticker="MSFT", count=120)
    assert [entry.data for entry in chart.evidence] == [evidence]
    assert sibling.evidence == []
