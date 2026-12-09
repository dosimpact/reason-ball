import pytest

from graph.primary_graphs.research_canvas_agent.node.openui.program import statements
from graph.primary_graphs.research_canvas_agent.node.turn_execution import (
    _draft_request,
    _ticker_binding,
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


@pytest.mark.parametrize(
    ("saved", "common"),
    [
        ({"state": {"$ticker": "MSFT", "$peer": "AMD"}}, "MSFT"),
        ({"ticker": "NVDA", "state": {"$peer": "AMD"}}, "NVDA"),
        ({"ticker": "NVDA", "state": {"$ticker": "TSLA", "$peer": {"value": "AMD"}}}, "NVDA"),
        ({"ticker": "", "state": {"$peer": "AMD", "$ticker": {"value": "MSFT"}}}, "MSFT"),
        ({"state": {"$peer": "AMD"}}, "META"),
    ],
)
def test_draft_ticker_grounds_linked_chart_without_changing_fixed_or_independent_charts(saved, common):
    program = (
        "root = Col([linked, fixed, comparison])\n"
        "$ticker = 'META'\n"
        '$peer = "TSLA"\n'
        'linkedSeries = Query("technical_analysis_chart",{ticker:$ticker},{bars:[]})\n'
        'fixedSeries = Query("technical_analysis_chart",{ticker:"AAPL"},{bars:[]})\n'
        'peerSeries = Query("technical_analysis_chart",{ticker:$peer},{bars:[]})\n'
        "linked = FinancialChartPlot(linkedSeries)\n"
        "fixed = FinancialChartPlot(fixedSeries)\n"
        "comparison = FinancialChartPlot(peerSeries)"
    )
    blocks = [
        {
            "id": name, "title": name, "declaration": name,
            "query": {"type": "price", "ticker": initial},
            "layout": {"x": 0, "y": 0, "w": 24, "h": 4},
        }
        for name, initial in (("linked", "META"), ("fixed", "AAPL"), ("comparison", "TSLA"))
    ]
    request = _draft_request(
        {"question": "세 차트의 종목을 설명해 주세요."},
        {**saved, "program": program, "blocks": blocks, "conversation": []},
    )
    assert request.ticker == common
    assert request.state == {"$ticker": common, "$peer": "AMD"}
    assert [block.query for block in request.canvas] == [
        PriceQuery(ticker=common), PriceQuery(ticker="AAPL"), PriceQuery(ticker="AMD"),
    ]


def test_tickerless_draft_does_not_inherit_a_ticker_from_run_input():
    request = _draft_request(
        {"question": "메모 내용을 설명해 주세요.", "ticker": "AAPL"},
        {"program": 'root = Col([note])\nnote = Text("메모")', "blocks": [{
            "id": "note", "title": "메모", "declaration": "note",
            "layout": {"x": 0, "y": 0, "w": 24, "h": 4},
        }], "conversation": []},
    )
    assert request.ticker is None
    assert request.state == {}
    assert request.canvas[0].query is None


@pytest.mark.parametrize("materialized", [False, True])
def test_legacy_visible_literal_is_kept_in_ai_context(materialized):
    block = {
        "id": "a", "title": "고정 종목", "query": {"type": "price", "ticker": "AAPL"},
        "layout": {"x": 0, "y": 0, "w": 24, "h": 4},
    }
    program = (
        "root = Col([saved_61_root])\n"
        "saved_61_root = FinancialChartPlot(saved_61_series)\n"
        'saved_61_series = Query("canvas_legacy_a",{ticker:"AAPL"},{bars:[]})'
    )
    document = {"state": {"$ticker": "MSFT"}, "conversation": [], "blocks": [block]}
    if materialized:
        document["program"] = program
        block["declaration"] = "saved_61_root"
    else:
        block["program"] = (
            "root = FinancialChartPlot(series)\n"
            'series = Query("technical_analysis_chart",{ticker:"AAPL"},{bars:[]})'
        )
    request = _draft_request({
        "question": "고정 종목을 확인해 주세요.",
        "canvas": [{
            "id": "a", "title": "고정 종목", "statement": "saved_61_root",
            "queryIsCurrent": True, "query": {"type": "price", "ticker": "AAPL"},
        }],
    }, document)
    assert request.canvas[0].query == PriceQuery(ticker="AAPL")


def test_new_independent_chart_does_not_take_existing_common_binding():
    lines = []
    ref = _ticker_binding({}, {"$ticker": "NVDA"}, "AAPL", "comparison", lines)
    assert ref == "$comparison_ticker"
    assert lines == ['$comparison_ticker = "AAPL"']
