import asyncio
import time

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from langgraph.errors import GraphRecursionError

from graph.primary_graphs.research_canvas_agent.node import deep_research


class DiagnosticModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


async def unexpected_read(query):
    pytest.fail("Unexpected connector request")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (None, "wall_clock_timeout"),
        (TimeoutError, "upstream_timeout"),
        (GraphRecursionError, "graph_recursion_limit"),
    ],
)
async def test_research_limits_log_distinct_causes(failure, reason, monkeypatch, caplog):
    class FailingModel(DiagnosticModel):
        async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
            if failure is None:
                await asyncio.Event().wait()
            raise failure()

    if failure is None:
        monkeypatch.setattr(deep_research, "_RESEARCH_TIMEOUT_SECONDS", 0)
    result = await deep_research.research_brief(
        FailingModel(responses=[AIMessage(content="fixture")]),
        "sensitive-fixture-prompt",
        None,
        unexpected_read,
        lambda _: None,
    )
    assert not result.completed
    assert f"research_limit_reached reason={reason}" in caplog.text
    assert "sensitive-fixture-prompt" not in caplog.text


@pytest.mark.asyncio
async def test_repeated_tool_calls_log_the_execution_limit(caplog):
    model = DiagnosticModel(responses=[AIMessage(content="", tool_calls=[
        {"name": "list_fred_series", "args": {}, "id": "loop-fixture"},
    ])])
    result = await deep_research.research_brief(model, "Find indicators.", None, unexpected_read, lambda _: None)
    assert not result.completed
    assert any(
        f"research_limit_reached reason={reason}" in caplog.text
        for reason in ("model_turn_limit", "graph_recursion_limit")
    )


@pytest.mark.parametrize(("question", "connected", "seconds"), [
    ("AAPL 회사 분석 캔버스를 만들어 줘", True, 150),
    ("AAPL 회사 분석 캔버스를 만들어 줘", False, 90),
    ("AAPL 10-K에서 매출만 알려줘", True, 90),
    ("DGS10 금리 조회", True, 90),
])
def test_research_deadline_matches_canvas_scope(question, connected, seconds):
    before = time.monotonic()
    prepared = deep_research.prepare_research(
        DiagnosticModel(responses=[]), question, None, unexpected_read, lambda _: None,
        canvas={} if connected else None,
    )
    assert isinstance(prepared, deep_research.PreparedResearch)
    assert before + seconds <= prepared.deadline <= time.monotonic() + seconds
