from datetime import date, timedelta
from types import SimpleNamespace
from typing import Annotated

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import Field

from graph.agents.research_canvas_agent.nodes import commit_turn, turn_execution
from graph.agents.research_canvas_agent.nodes.canvas_templates import (
    STARTER_TEMPLATES,
)
from graph.agents.research_canvas_agent.nodes.conversation import project_conversation
from graph.agents.research_canvas_agent.nodes.deep_research import research_brief
from graph.agents.research_canvas_agent.nodes.openui.program import statements
from graph.agents.research_canvas_agent.nodes.openui.starter_examples import (
    STARTER_DEFINITIONS,
)
from graph.agents.research_canvas_agent.nodes.planning import _plan_turn
from graph.agents.research_canvas_agent.schemas import (
    ClosingPriceQuery,
    SecQuarterQuery,
    SecQuery,
)
from graph.agents.research_canvas_agent.tools.research import sec_research
from graph.agents.research_canvas_agent.workflow import (
    build_research_canvas_agent,
)
from graph.identifiers import RESEARCH_CANVAS_COMMIT_NODE


class ToolModel(FakeMessagesListChatModel):
    tool_sets: list[set[str]] = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        self.tool_sets.append({candidate.name for candidate in tools})
        return self


def _tool_call(name, **args):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": name}])


async def _no_read(query):
    pytest.fail(f"Unexpected data reader call: {query}")


@pytest.fixture
def host_staging(monkeypatch):
    stages, commits = [], []

    async def stage(source, edits, selected_ids):
        assert not selected_ids
        operation, = edits
        assert operation["kind"] == "create"
        declarations = {}
        blocks = []
        for patch in operation["patches"]:
            declarations.update(statements(patch["program"]))
            for block in patch.get("blocks", []):
                name = block["statement"]
                blocks.append({"id": name, "declaration": name, "title": block["title"]})
        candidate = {**source, "program": "\n".join(declarations.values()), "blocks": blocks}
        stages.append(candidate)
        return candidate

    async def commit(source, patches, selected_ids, turn):
        assert not patches and not selected_ids
        commits.append(turn)
        return {**source, "conversation": [turn]}

    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    monkeypatch.setattr(commit_turn, "commit_draft_turn", commit)
    return stages, commits


async def _managed_graph(model, thread_id, **kwargs):
    graph = build_research_canvas_agent(
        model=model, canvas_agent=research_brief, reader=_no_read, **kwargs,
    ).builder.compile(checkpointer=InMemorySaver())
    config: RunnableConfig = {"configurable": {"thread_id": thread_id}}
    document = {"id": "draft", "title": "Draft", "program": "", "ticker": "", "blocks": [], "conversation": []}
    await graph.aupdate_state(config, {
        "canvasDocument": document, "canvasRevision": 1,
    }, as_node=RESEARCH_CANVAS_COMMIT_NODE)
    return graph, config


@pytest.mark.asyncio
async def test_template_tool_stages_existing_example_once_across_commit_resume(host_staging):
    example = STARTER_TEMPLATES["sample-financials"]
    checked = []

    async def validate(program):
        checked.append(program)
        return []

    model = ToolModel(responses=[
        _tool_call("add_canvas_template", template_id="sample-financials"),
        AIMessage(content=example.answer),
    ])
    graph, config = await _managed_graph(model, "template", validator=validate)
    await graph.ainvoke({
        "question": STARTER_DEFINITIONS["sample-financials"][0], "expectedRevision": 1, "turnId": "template-turn",
    }, config, interrupt_before=[RESEARCH_CANVAS_COMMIT_NODE])
    paused = await graph.aget_state(config)
    stages, commits = host_staging
    assert paused.next == (RESEARCH_CANVAS_COMMIT_NODE,)
    assert paused.values["canvasRevision"] == 1
    assert paused.values["canvasDocument"]["blocks"] == []
    candidate, = stages
    assert not commits
    assert checked == [example.inline_program]
    assert [block["title"] for block in candidate["blocks"]] == [panel.title for panel in example.panels]
    declarations = statements(candidate["program"])
    for panel in example.panels:
        assert all(declarations.get(name) == value for name, value in statements(panel.declarations).items())

    await graph.ainvoke(None, config)
    output = (await graph.aget_state(config)).values
    assert output["canvasRevision"] == 2 and len(stages) == len(commits) == 1
    assert {"edit_canvas", "add_canvas_template"} <= model.tool_sets[0]
    assert len(model.tool_sets) == 1  # Final synthesis runs with no editing tools.
    turn, = project_conversation(output)
    assert turn["inlineChatProgram"] == example.inline_program
    assert turn["answer"] == example.answer
    activities = [activity for activity in turn["activities"] if activity["type"] == "tool"]
    assert [(activity["name"], activity["status"]) for activity in activities] == [("add_canvas_template", "success")]


@pytest.mark.asyncio
async def test_managed_quote_is_passed_to_the_agent_without_editing(monkeypatch):
    class QuoteModel(ToolModel):
        def _generate(self, messages, *args, **kwargs):
            question = next(message.text for message in messages if isinstance(message, HumanMessage))
            assert "인용한 핵심 숫자" in question
            assert "note" in question
            return super()._generate(messages, *args, **kwargs)

    model = QuoteModel(responses=[AIMessage(content="선택한 기존 자료를 설명합니다.")])
    graph, config = await _managed_graph(model, "quoted-research")
    base = (await graph.aget_state(config)).values["canvasDocument"]
    document = {
        **base,
        "program": 'root = Col([note])\nnote = Card([Text("인용한 핵심 숫자")])',
        "blocks": [{
            "id": "note", "declaration": "note", "title": "기존 자료",
            "layout": {"x": 0, "y": 0, "w": 24, "h": 4},
        }],
    }

    async def commit(source, patches, selected_ids, turn):
        assert not patches and selected_ids == ["note"]
        return {**source, "conversation": [turn]}

    monkeypatch.setattr(commit_turn, "commit_draft_turn", commit)
    await graph.aupdate_state(config, {"canvasDocument": document}, as_node=RESEARCH_CANVAS_COMMIT_NODE)
    await graph.ainvoke({
        "question": "선택한 문장이 무슨 뜻이야?", "expectedRevision": 1, "turnId": "quote",
        "contextMode": "auto", "selectedIds": ["note"],
        "quote": {"id": "note", "text": "인용한 핵심 숫자"},
    }, config)
    state = (await graph.aget_state(config)).values
    assert state["canvasDocument"]["program"] == document["program"]
    assert state["canvasRevision"] == 2
    turn, = project_conversation(state)
    assert turn["answer"] == "선택한 기존 자료를 설명합니다."
    assert "edit_canvas" in model.tool_sets[0]


@pytest.mark.asyncio
async def test_managed_template_cannot_publish_when_commit_fails(host_staging, monkeypatch):
    async def reject_commit(*_args, **_kwargs):
        raise ValueError("Host rejected commit")

    monkeypatch.setattr(commit_turn, "commit_draft_turn", reject_commit)
    model = ToolModel(responses=[
        _tool_call("add_canvas_template", template_id="field-notes"),
        AIMessage(content="예제를 준비했습니다."),
    ])
    graph, config = await _managed_graph(model, "template-rollback")
    events = []
    with pytest.raises(ValueError, match="마치지 못했습니다"):
        async for event in graph.astream({
            "question": STARTER_DEFINITIONS["field-notes"][0], "expectedRevision": 1, "turnId": "rollback",
        }, config, stream_mode="custom"):
            events.append(event)
    state = (await graph.aget_state(config)).values
    assert len(host_staging[0]) == 1
    assert state["canvasDocument"]["blocks"] == []
    assert project_conversation(state) == []
    assert state["canvasRevision"] == 1
    assert not any(event["type"] == "done" for event in events)


@pytest.mark.asyncio
async def test_explicit_pilot_skill_runs_one_search_and_synthesis(host_staging, monkeypatch):
    monkeypatch.setenv("SEC_LEXICAL_PILOT_GENERATION", "fixture")
    monkeypatch.setenv("SEC_LEXICAL_PILOT_MODE", "C")
    calls = []
    evidence_url = "/api/fastapi-langgraph/research-canvas/data/sec-pilot-evidence?generationId=fixture&evidenceId=sec-pilot%3Afixture%3Aitem"

    @tool
    async def search_sec_lexical_pilot(
        query: str, asOf: str, forms: Annotated[list[str], Field(max_length=3)],
    ) -> dict:
        """Retrieve fixture SEC filing evidence."""
        calls.append(("search", query, asOf, forms))
        return {
            "status": "ready", "source": "SEC EDGAR", "rows": [{
                "ticker": "NVDA", "filingId": "fixture-filing", "form": "10-K",
                "filingDate": "2025-02-15", "itemCode": "1A",
                "sourceUrl": "https://www.sec.gov/Archives/source", "evidenceUrl": evidence_url,
                "excerpt": "The site uses liquid cooling.", "paths": [],
            }],
        }

    def build_pilot(generation, mode):
        assert (generation, mode) == ("fixture", "C")
        return search_sec_lexical_pilot

    class SynthesisModel:
        async def ainvoke(self, messages):
            calls.append(("synthesis", messages[1].text))
            return AIMessage(content="공시에서 액체 냉각 설비를 확인했습니다.")

    monkeypatch.setattr(sec_research, "build_canvas_sec_pilot_tool", build_pilot)
    graph, config = await _managed_graph(SynthesisModel(), "explicit-pilot")
    question = "2025-02-28 기준 10-K에서 냉각 설비를 찾아줘."
    await graph.ainvoke({
        "question": question, "expectedRevision": 1, "turnId": "pilot-turn", "skillIds": ["sec-filing-pilot"],
    }, config)
    assert calls[0] == ("search", question, "2025-02-28", ["10-K"])
    assert len(calls) == 2 and calls[1][0] == "synthesis"
    assert "The site uses liquid cooling." in calls[1][1]
    candidate, = host_staging[0]
    turn, = host_staging[1]
    assert evidence_url in candidate["program"] and evidence_url in turn["answer"]


@pytest.mark.asyncio
async def test_ttm_tools_use_unadjusted_close_and_reject_facts_after_price_date():
    queries = []

    async def read(query):
        queries.append(query)
        if isinstance(query, ClosingPriceQuery):
            return {
                "currency": "USD", "auto_adjust": False, "source": "Yahoo Finance",
                "bars": [{"time": "2026-02-05", "close": 100}],
            }
        assert query == SecQuarterQuery(ticker="NVDA", metric="dilutedEps", quarters=2, through=date(2026, 2, 5))
        row = {
            "metric": "dilutedEps", "unit": "USD/shares", "periodStart": "2025-10-01",
            "periodEnd": "2025-12-31", "filed": "2026-02-01", "form": "10-Q",
            "filingUrl": "https://www.sec.gov/Archives/example", "value": 2,
        }
        return {"source": "SEC EDGAR", "rows": [row, {**row, "filed": "2026-02-10", "value": 3}]}

    model = ToolModel(responses=[
        _tool_call("read_market_closes", ticker="NVDA", count=2, auto_adjust=False),
        _tool_call("read_sec_quarters", ticker="NVDA", metric="dilutedEps", quarters=2, through="2026-02-05"),
        AIMessage(content="분기 희석 EPS 자료 한 건을 확인했습니다."),
    ])
    result = await research_brief(model, "NVDA TTM PER 자료를 확인해 줘.", "NVDA", read, lambda _: None, canvas={})
    assert result.completed and len(queries) == 2
    price, quarters = [observation["payload"] for observation in result.observations.values()]
    assert price["autoAdjust"] is False and price["asOf"] == quarters["through"] == "2026-02-05"
    row, = quarters["rows"]
    assert row["value"] == 2 and row["unit"] == "USD/shares"
    assert len(quarters["missingPeriods"]) == quarters["missingCount"] == 1
    assert quarters["sources"] == [{"id": row["periodEnd"], "url": row["filingUrl"]}]


@pytest.mark.asyncio
async def test_revenue_tool_filters_mixed_filing_rows_before_preview_limit():
    ends = [date(2026, 9, 30) - timedelta(days=91 * index) for index in range(8)]
    quarters = [{
        "metric": "revenue",
        "unit": "USD",
        "value": 5e9,
        "form": "10-Q",
        "periodStart": (end - timedelta(days=90)).isoformat(),
        "periodEnd": end.isoformat(),
        "filed": (end + timedelta(days=30)).isoformat(),
        "fiscalQuarter": "Q1",
        "fiscalYear": 2026,
        "filingUrl": f"https://www.sec.gov/Archives/{end.isoformat()}",
    } for end in ends]
    mixed = [
        {**row, "metric": metric}
        for row in quarters
        for metric in ("revenue", "netIncome", "operatingIncome", "dilutedEps")
    ]
    annual = {**quarters[0], "periodStart": "2025-10-01", "value": 50e9, "form": "10-K"}

    async def read(query):
        assert query == SecQuarterQuery(ticker="AAPL", metric="revenue", quarters=8)
        return {
            "source": "SEC EDGAR", "sourceUrl": "https://www.sec.gov/Archives/annual",
            "rows": [*mixed, annual], "annualFinancials": [{"periodEnd": "2026-09-30", "revenue": 50e9}],
        }

    model = ToolModel(responses=[
        _tool_call("read_company_filings", ticker="AAPL", revenue_quarters=8),
        AIMessage(content="8개 분기의 매출을 확인했습니다."),
    ])
    result = await research_brief(model, "AAPL 분기 매출", "AAPL", read, lambda _: None, canvas={})
    observation, = result.observations.values()
    payload = observation["payload"]
    assert payload["observationCount"] == 8 and payload["missingCount"] == 0
    assert [row["periodEnd"] for row in payload["rows"]] == [end.isoformat() for end in reversed(ends)]
    assert all(row["metric"] == "revenue" and row["revenueUsdBillions"] == 5 for row in payload["rows"])
    assert payload["sourceUrl"] == quarters[0]["filingUrl"]
    assert payload["sources"] == [
        {"id": row["periodEnd"], "url": row["filingUrl"]} for row in reversed(quarters)
    ]


@pytest.mark.asyncio
async def test_net_income_observation_preserves_reported_losses():
    async def read(query):
        assert query == SecQuarterQuery(ticker="AAPL", metric="netIncome", quarters=1)
        return {"source": "SEC EDGAR", "rows": [{
            "metric": "netIncome", "unit": "USD", "value": -300,
            "periodStart": "2026-01-01", "periodEnd": "2026-03-31", "filed": "2026-05-01",
            "form": "10-Q", "filingUrl": "https://www.sec.gov/Archives/quarter",
        }]}

    model = ToolModel(responses=[
        _tool_call("read_sec_quarters", ticker="AAPL", metric="netIncome", quarters=1),
        AIMessage(content="300 USD의 연결 순손실이 보고됐습니다."),
    ])
    result = await research_brief(model, "최근 연결 순이익", "AAPL", read, lambda _: None)
    observation, = result.observations.values()
    payload = observation["payload"]
    assert payload["unit"] == "USD" and payload["rows"][0]["value"] == -300
    assert payload["observationCount"] == 1 and payload["missingPeriods"] == []


@pytest.mark.asyncio
async def test_standard_company_overview_repairs_missing_chart_and_keeps_one_interpretation():
    annual = {
        "evidenceKind": "annual_company_financials",
        "ticker": "NVDA",
        "rows": [{"periodEnd": "2026-01-25", "revenueBillions": 215.938, "operatingIncomeBillions": 130,
                  "filingUrl": "https://www.sec.gov/Archives/source"}],
    }
    table = {
        "type": "observation", "title": "연간 실적", "plot": "table", "observation_id": "annual",
        "category": "periodEnd", "value_fields": ["revenueBillions", "filingUrl"],
    }
    chart = {**table, "title": "매출 추이", "plot": "bar", "value_fields": ["revenueBillions", "operatingIncomeBillions"]}
    prose = {"type": "prose", "title": "기업 소개"}
    prompts = []

    async def plan(messages):
        prompts.append(messages[-1].text)
        return {"panels": [prose, table, *([chart] if len(prompts) > 1 else [])], "synthesize_evidence": True}

    class Model:
        def with_structured_output(self, *_args, **_kwargs):
            return SimpleNamespace(ainvoke=plan)

    result = await _plan_turn(
        Model(), {"question": "기업 소개, 차트, 공시 표를 추가해 주세요.", "turnContext": "NVDA에 대해서 소개하는 캔버스 만들어주세요."},
        {"annual": {"tool": "read_company_filings", "args": {"ticker": "NVDA"}, "payload": annual}},
        panel_destination="canvas",
    )

    assert "chart of revenueBillions by periodEnd" in prompts[1]
    assert "operatingIncomeBillions by periodEnd" in prompts[1]
    assert {(panel.observation_id, panel.plot) for panel in result.panels if panel.type == "observation"} == {
        ("annual", "table"), ("annual", "bar"),
    }
    assert result.synthesize_evidence is False


@pytest.mark.asyncio
async def test_freeform_filing_overview_keeps_only_the_grounded_interpretation():
    class Model:
        def with_structured_output(self, *_args, **_kwargs):
            async def plan(_messages):
                return {"panels": [{"type": "prose", "title": "사업과 공시 해석"}], "synthesize_evidence": True}
            return SimpleNamespace(ainvoke=plan)

    result = await _plan_turn(
        Model(), {"question": "NVIDIA 회사 분석", "turnContext": "NVIDIA의 기본 회사 분석 캔버스를 만들어 줘"},
        {
            "filing": {"tool": "read_filing_report", "args": {}, "payload": {}},
            "annual": {"tool": "read_company_filings", "args": {}, "payload": {"evidenceKind": "annual_company_financials"}},
        }, panel_destination="canvas",
    )
    assert result.panels[0].type == "prose"
    assert result.synthesize_evidence is False


@pytest.mark.asyncio
async def test_company_overview_uses_a_comparable_fiscal_year_series():
    async def read(query):
        assert query == SecQuery(ticker="NVDA")
        return {
            "source": "SEC EDGAR",
            "annualFinancials": [
                {"periodEnd": "2026-01-25", "revenue": 215.938e9, "operatingIncome": -1.25e9, "operatingMarginPct": -0.58,
                 "filed": "2026-02-25", "filingUrl": "https://www.sec.gov/Archives/edgar/data/1045810/2026"},
                {"periodEnd": "2024-01-28", "revenue": 60.922e9, "operatingMarginPct": 54.1},
                {"periodEnd": "2025-01-26", "revenue": 130.497e9,
                 "filingUrl": "https://www.sec.gov/Archives/edgar/data/1045810/2025"},
            ],
        }

    model = ToolModel(responses=[
        _tool_call("read_company_filings", ticker="NVDA", annual_years=3),
        AIMessage(content="검증된 연간 매출을 확인했습니다."),
    ])
    result = await research_brief(
        model, "NVDA에 대해서 소개하는 캔버스 만들어주세요.", "NVDA", read,
        lambda _: None, canvas={},
    )
    observation, = result.observations.values()
    payload = observation["payload"]
    assert payload["evidenceKind"] == "annual_company_financials"
    assert payload["missingCount"] == 1
    assert [row["revenueBillions"] for row in payload["rows"]] == [130.497, 215.938]
    assert [row["operatingIncomeBillions"] for row in payload["rows"]] == [None, -1.25]
    assert payload["fieldUnits"]["operatingIncomeBillions"] == "billion USD"
    assert payload["rows"][0]["operatingMarginPct"] is None
    assert payload["fieldUnits"]["revenueBillions"] == "billion USD"


@pytest.mark.asyncio
@pytest.mark.parametrize("rsi_period", [None, 2, 7, 14, 50])
async def test_chart_edit_returns_displayed_adjusted_window_even_after_raw_read(host_staging, rsi_period):
    from graph.agents.research_canvas_agent.nodes.deep_research import ResearchResult
    from graph.agents.research_canvas_agent.schemas import Plan, PriceQuery

    raw = ClosingPriceQuery(ticker="NVDA", count=3)
    adjusted = PriceQuery(ticker="NVDA", count=3)
    reads = []

    async def read(query):
        reads.append(type(query))
        first_close = 218.29 if isinstance(query, ClosingPriceQuery) else 217.94
        return {
            "source": "Yahoo Finance", "symbol": "NVDA", "currency": "USD",
            "auto_adjust": not isinstance(query, ClosingPriceQuery),
            "as_of": "2026-09-15", "warnings": [],
            "bars": [{"time": "2026-09-11", "close": first_close}, {"time": "2026-09-14", "close": 220},
                     {"time": "2026-09-15", "close": 217.94}],
        }

    async def orchestrate(model, question, ticker, lookup, status, *, stage_canvas_edit, **kwargs):
        assert (await lookup(raw))["bars"][0]["close"] == 218.29
        result = await stage_canvas_edit([{"kind": "create", "instruction": question}], {})
        prices, = result["chartPrices"]
        snapshot = await lookup(adjusted)
        assert prices.pop("rsi", None) == (None if rsi_period is None else {
            "period": rsi_period, "asOf": "2026-09-15", "value": 50 if rsi_period == 2 else None,
            "warmupBarsInDisplayedWindow": rsi_period,
        })
        assert prices == {
            "ticker": "NVDA", "interval": "1d", "count": 3, "currency": "USD", "autoAdjust": True,
            "firstBar": snapshot["bars"][0], "lastBar": snapshot["bars"][-1],
        }
        assert prices["firstBar"]["close"] == 217.94
        for summarize in (turn_execution._bounded_evidence, turn_execution._synthesis_evidence):
            assert summarize(snapshot)["autoAdjust"] is True
            assert summarize(await lookup(raw))["autoAdjust"] is False
        return ResearchResult("캔버스에 수정주가를 표시했습니다.", {})

    class Model:
        def with_structured_output(self, schema, **kwargs):
            assert schema is Plan

            async def invoke(messages):
                indicators = [{"name": "RSI", "parameters": {"timeperiod": rsi_period}}] if rsi_period else []
                if rsi_period in (7, 50):
                    indicators = [{"name": "RSI", "timeperiod": rsi_period, "parameters": {}}]
                return {"panels": [{"type": "price", "ticker": "NVDA", "count": 3, "title": "종가", "indicators": indicators}]}

            return SimpleNamespace(ainvoke=invoke)

    async def validate(_program):
        return []

    document = {"id": "draft", "title": "가격", "program": "", "blocks": [], "conversation": []}
    state = {"question": "NVDA 최근 3거래일 가격을 표시해 줘."}
    _, run = turn_execution.build_turn_execution(model=Model(), reader=read, canvas_agent=orchestrate, validator=validate)
    await run(state, turn_execution._draft_request(state, document), document, lambda _: None)
    assert reads == [ClosingPriceQuery, PriceQuery]
    if rsi_period:
        program = host_staging[0][0]["program"]
        assert f"$rsiPeriod = {rsi_period}" in program
        assert "Slider($rsiPeriod,2,50,1," in program
        assert "ResearchCanvasRsi(price,$rsiPeriod)" in program
        assert "FinancialChartPlot(price)" in program


@pytest.mark.asyncio
@pytest.mark.parametrize("topic", ["전력·냉각", "HBM과 반도체 제조 장비"])
async def test_no_pilot_generation_commits_scoped_alternative(monkeypatch, host_staging, topic):
    monkeypatch.delenv("SEC_LEXICAL_PILOT_GENERATION", raising=False)
    monkeypatch.delenv("SEC_LEXICAL_PILOT_ONLY", raising=False)
    url = "https://www.sec.gov/Archives/edgar/data/1/123/abc.htm"

    async def originals(question):
        return {
            "mode": "edgar_request_graph",
            "scopeNote": "직접 거래는 확인하지 못했습니다.",
            "rows": [{"ticker": "Issuer", "form": "10-K", "filingDate": "2025-01-02",
                      "reportDate": "2024-12-31", "filingId": "123", "sourceUrl": url,
                      "evidenceUrl": url, "topic": topic, "evidenceClass": "의존·조달 위험 언급",
                      "excerpt": "Our evidence sentence."}],
        }

    monkeypatch.setattr(turn_execution, "filing_alternative", originals)
    graph, config = await _managed_graph(object(), "no-pilot")
    await graph.ainvoke({"question": f"SEC 어휘 그래프 파일럿에서 {topic} 비교해줘",
                         "expectedRevision": 1, "turnId": "test-fallback"}, config)
    turn, = host_staging[1]
    assert "공시 색인" in turn["answer"] and "직접 거래" in turn["answer"]
    program = host_staging[0][0]["program"]
    assert url in turn["answer"] and url in program
    assert "요청별 EDGAR 어휘 그래프" in program
    assert "의존·조달 위험 언급" in program and "2024-12-31" in program


@pytest.mark.asyncio
async def test_connected_budget_saves_verified_partial_without_edit(monkeypatch):
    from graph.agents.research_canvas_agent.nodes import deep_research

    async def read(query):
        return {"source": "FRED", "unit": "Percent", "series": query.series,
                "rows": [{"date": "2025-01-01", "value": 4.5}]}

    class PartialModel(ToolModel):
        async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
            if len(messages) > 3:
                raise TimeoutError
            return await super()._agenerate(messages, **kwargs)

    monkeypatch.setattr(deep_research, "_MAX_MODEL_TURNS", 2)
    model = PartialModel(responses=[_tool_call("read_fred_series", series="DFF")])
    graph = build_research_canvas_agent(model=model, canvas_agent=research_brief, reader=read).builder.compile(
        checkpointer=InMemorySaver())
    config: RunnableConfig = {"configurable": {"thread_id": "partial"}}
    document = {"id": "draft", "title": "Draft", "blocks": [], "conversation": []}
    await graph.aupdate_state(config, {"canvasDocument": document, "canvasRevision": 1},
                              as_node=RESEARCH_CANVAS_COMMIT_NODE)

    async def commit(source, patches, selected_ids, turn):
        assert not patches
        return {**source, "conversation": [turn]}

    monkeypatch.setattr(commit_turn, "commit_draft_turn", commit)
    state = await graph.ainvoke({"question": "DFF와 다른 지표 비교", "expectedRevision": 1, "turnId": "budget"}, config)
    answer = project_conversation(state)[-1]["answer"]
    assert "실행 한도" in answer and "2025-01-01 4.5 Percent" in answer


@pytest.mark.asyncio
async def test_earnings_release_and_calendar_keep_separate_filing_dates():
    calendar = {"periodEnd": "2025-12-31", "form": "10-K", "accession": "0001234567-26-000002",
                "filed": "2026-02-10"}
    release = {"metric": "netIncome", "unit": "USD", "value": 320,
               "periodStart": "2025-10-01", "periodEnd": "2025-12-31", "filed": "2026-02-08",
               "form": "8-K", "quarterlySource": "secEarningsExhibit",
               "accession": "0001234567-26-000001", "filingUrl": "https://www.sec.gov/Archives/release"}

    async def read(query):
        return {"source": "SEC EDGAR", "rows": [release], "quarterlyFilings": [calendar]}

    model = ToolModel(responses=[
        _tool_call("read_sec_quarters", ticker="XYZ", metric="netIncome", quarters=1),
        AIMessage(content="분기 실적 요약"),
    ])
    result = await research_brief(model, "최근 분기 순이익", "XYZ", read, lambda _: None)
    observation, = result.observations.values()
    payload = observation["payload"]
    assert payload["rows"][0]["filed"] == "2026-02-08"
    assert payload["rows"][0]["accession"] == release["accession"]
    assert payload["quarterlyFilings"] == [calendar]
    assert "distinct submissions" in payload["dateBasis"]
    assert payload["missingCount"] == 0


@pytest.mark.asyncio
async def test_managed_oecd_template_reports_the_same_vintage_as_the_checklist(host_staging, monkeypatch):
    async def snapshot():
        return {
            "oecd": [{"date": "2024-07-01", "value": 101.23}],
            "fred": [{"date": "2024-06-01", "value": 99.08}],
            "fetched": "2024-08-08", "fredUpdated": "2024-07-12", "common": [],
        }

    monkeypatch.setattr(turn_execution, "cli_comparison", snapshot)
    model = ToolModel(responses=[
        _tool_call("add_canvas_template", template_id="business-cycle"),
        AIMessage(content="공식 OECD 6월이 최신입니다."),
    ])
    graph, config = await _managed_graph(model, "cli-vintage")
    await graph.ainvoke({
        "question": "미국 OECD 경기선행지수와 내 경기 판단을 기록할 체크리스트를 만들어 주세요.",
        "expectedRevision": 1, "turnId": "cli-vintage",
    }, config)

    stages, _ = host_staging
    candidate, = stages
    turn, = project_conversation((await graph.aget_state(config)).values)
    assert turn["answer"].startswith("OECD 원자료 2024-07 · 101.23 / FRED 재배포 2024-06 · 99.08.")
    assert 'cli = {"rows": [{"date": "2024-07-01", "value": 101.23}]}' in candidate["program"]
