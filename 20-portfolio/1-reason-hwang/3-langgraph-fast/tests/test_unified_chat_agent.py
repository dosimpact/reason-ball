"""One native thread runs both chart and full TA-Lib tools without mixing state."""

import json

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from graph.primary_graphs.unified_chat_agent.workflow import build_unified_chat_agent
from tests.test_sec_tools import call
from tests.test_talib_agent_graph import fetcher


class Model(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        names = [tool.name for tool in tools]
        assert len(names) == len(set(names))
        assert {
            "get_price_ohlcv",
            "get_talib_price_ohlcv",
            "read_latest_sec_filing_items",
            "list_modeling_runs_sec",
        }.issubset(names)
        assert "task" not in names
        return self

    def with_structured_output(self, schema):
        return PresentationModel()


class PresentationModel:
    async def ainvoke(self, messages):
        payload = json.loads(messages[-1].content)
        context = payload["presentationContext"]
        assert "canvasItems" not in context
        assert context["chartQuery"]["ticker"] == "AAPL"
        assert payload["evidence"]["talib"]["results"][0]["id"] == "average"
        return {"program": 'root = Text("preview")'}



async def validate(_):
    return []


async def followups(*_):
    return {"followUps": ["다른 종목도 분석해 줘."], "followUpsStatus": "ready"}


def fixture_fetcher(*args):
    fixture = fetcher(*args)
    fixture.cache_hit = False
    return fixture


@pytest.mark.asyncio
async def test_mixed_analysis_and_plain_follow_up():
    model = Model(
        responses=[
            call("get_price_ohlcv", ticker="AAPL"),
            call("analyze_ohlcv_with_talib"),
            call("get_talib_price_ohlcv", ticker="AAPL"),
            call(
                "run_talib_functions",
                requests=[
                    {
                        "id": "average",
                        "function": "SMA",
                        "inputs": {"price": {"dataset": "AAPL:1d", "field": "close"}},
                    }
                ],
            ),
            AIMessage(content="두 계산 결과를 비교했습니다."),
            AIMessage(content="SMA는 단순 이동평균입니다."),
        ]
    )
    exported = build_unified_chat_agent(
        model=model,
        fetcher=fixture_fetcher,
        validator=validate,
        followups=followups,
    )
    graph = exported.builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "mixed-analysis"}}
    result = await graph.ainvoke(
        {
            "canvas_context": {},  # Older clients send an empty panel selection.
            "messages": [
                {
                    "role": "user",
                    "content": "AAPL 기술적 분석과 네이티브 SMA를 비교해 줘.",
                }
            ],
        },
        config,
    )
    assert result["analysis_result"]["symbol"] == "AAPL"
    assert result["results"]["average"]["status"] == "success"
    assert [
        message.name
        for message in result["messages"]
        if isinstance(message, ToolMessage)
    ] == [
        "get_price_ohlcv",
        "analyze_ohlcv_with_talib",
        "get_talib_price_ohlcv",
        "run_talib_functions",
    ]
    presentation = result["presentation"]
    assert set(presentation) == {"id", "program"}
    assert "canvas_reports" not in result
    # Existing checkpoints can still contain an older presentation envelope.
    legacy = {**presentation, "canvasItems": [{"id": "retired-chart"}]}
    await graph.aupdate_state(config, {"presentation": legacy}, as_node="finalize")
    assert (await graph.aget_state(config)).values["presentation"] == legacy
    follow_up = await graph.ainvoke(
        {
            "messages": [{"role": "user", "content": "SMA의 뜻은?"}],
            "canvas_context": {
                "reportId": presentation["id"],
                "elementId": "obsolete",
                "quote": "Analyze a different security",
                "request": {"ticker": "MSFT", "count": 60},
            },
        },
        config,
    )
    assert follow_up["messages"][-1].content == "SMA는 단순 이동평균입니다."
    assert follow_up["presentation"] is None
    assert follow_up["current_result_ids"] == []
    assert "canvas_reports" not in follow_up
    assert "average" in follow_up["results"]


class FailedExtractionModel:
    async def ainvoke(self, messages):
        payload = json.loads(messages[-1].content)
        assert any(
            "Revenue increased during the fiscal year." in excerpt
            for excerpts in payload["sources"].values()
            for excerpt in excerpts
        )
        raise RuntimeError("fixture provider failure")


class SecModel(Model):
    def with_structured_output(self, schema):
        if schema.__name__ == "FinancialEvidence":
            return FailedExtractionModel()
        raise AssertionError(
            "Verified financial reports must bypass presentation-model synthesis"
        )


@pytest.mark.asyncio
async def test_sec_original_evidence_and_unverified_financial_answer():
    from tests.test_sec_intelligent_ui import FILING
    from tests.test_sec_tools import client_with

    calls = []
    model = SecModel(
        responses=[
            call(
                "read_latest_sec_filing_items",
                cik=FILING["cik"],
                items=["7"],
                question="Revenue",
            ),
            AIMessage(content="The business earned invented USD 10000."),
        ]
    )
    graph = build_unified_chat_agent(
        model=model,
        client=client_with(calls),
        validator=validate,
        followups=followups,
    )
    result = await graph.ainvoke(
        {
            "messages": [
                {"role": "user", "content": "Analyze recent SEC revenue disclosures."}
            ],
        }
    )
    report = result["sec_report"]
    assert [request.method for request in calls] == ["GET", "GET"]
    assert "invented USD 10000" not in result["messages"][-1].content
    assert report["financialVerification"]["extractionFailed"]
    assert report["sources"][0]["accessionNo"] == FILING["accessionNo"]
    assert result["presentation"]["program"] == (
        "root = Markdown(" + json.dumps(report["report"], ensure_ascii=False) + ")"
    )


@pytest.mark.asyncio
async def test_read_request_cannot_dispatch_modeling_mutation():
    from tests.test_sec_intelligent_ui import FILING
    from tests.test_sec_tools import client_with

    calls = []
    model = Model(
        responses=[
            call(
                "start_sec_modeling",
                cik=FILING["cik"],
                accessionNo=FILING["accessionNo"],
                stage=1,
            ),
            AIMessage(content="공시 상태 조회에는 새 모델링을 시작할 필요가 없습니다."),
        ]
    )
    graph = build_unified_chat_agent(
        model=model,
        client=client_with(calls),
        validator=validate,
        followups=followups,
    )
    result = await graph.ainvoke(
        {
            "messages": [
                {"role": "user", "content": "Check the status of stage 1 for Apple."}
            ],
        }
    )
    assert calls == []
    errors = [
        message for message in result["messages"] if isinstance(message, ToolMessage)
    ]
    assert errors[0].status == "error"
    assert "explicit action" in errors[0].content


@pytest.mark.asyncio
async def test_explicit_modeling_start_dispatches_scoped_request():
    from tests.test_sec_intelligent_ui import FILING
    from tests.test_sec_modeling_agent import Client

    client = Client({"status": "QUEUED"})
    model = Model(
        responses=[
            call(
                "start_sec_modeling",
                cik=FILING["cik"],
                accessionNo=FILING["accessionNo"],
                stage=1,
            ),
            AIMessage(content="모델링 실행을 요청했습니다. 상태는 대기 중입니다."),
        ]
    )
    graph = build_unified_chat_agent(
        model=model, client=client, validator=validate, followups=followups
    )
    result = await graph.ainvoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": "Please start Apple's model 1 for the selected filing.",
                }
            ],
        }
    )
    assert len(client.calls) == 1
    method, path, _, _ = client.calls[0]
    assert method == "POST"
    assert (
        path == f"modeling/filings/{FILING['cik']}/{FILING['accessionNo']}/model-1/runs"
    )
    assert result["sec_report"]["toolCalls"][0]["name"] == "start_sec_modeling"
