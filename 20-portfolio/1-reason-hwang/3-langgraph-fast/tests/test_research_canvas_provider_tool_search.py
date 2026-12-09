import httpx
import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool
from openai import BadRequestError

from graph.primary_graphs.research_canvas_agent.node import deep_research
from graph.primary_graphs.research_canvas_agent.node.deep_research import (
    _invoke_loop,
    _research_inputs,
    _ResearchTools,
)
from graph.provider.ui_model import ModelSettings


@tool
def read_company_filings() -> dict:
    """Read a local filing for the issuer."""
    return {"status": "ready"}


@tool
def read_market_closes() -> dict:
    """Read end-of-day market prices."""
    return {"status": "ready"}


@tool
def edit_canvas() -> dict:
    """Stage a validated edit."""
    return {"status": "staged"}


@tool
def collect_missing_sec_filings() -> dict:
    """Collect missing filing evidence."""
    return {"status": "collected"}


TOOLS = [read_company_filings, read_market_closes, edit_canvas, collect_missing_sec_filings]


def research_guard(*, collection_available=False):
    return _ResearchTools(
        {*(item.name for item in TOOLS), "write_todos"},
        {"read_company_filings", "read_market_closes"},
        set(),
        lambda _: None,
        None,
        lambda: collection_available,
    )


def capture_model(monkeypatch, responses, *, provider="oauth-proxy", model_name="gpt-6.1-terra"):
    model = ModelSettings(provider, model_name, "http://127.0.0.1:1234/v1", "local-test").build()
    requests = []
    replies = iter(responses)

    async def reply(self, messages, config=None, **kwargs):
        payload = self._get_request_payload(messages, **kwargs)
        requests.append(payload.get("tools", []))
        step = next(replies)
        if isinstance(step, Exception):
            raise step
        return step(messages) if callable(step) else step

    monkeypatch.setattr(type(model), "ainvoke", reply)
    return model, requests


def functions(request):
    return {item["name"]: item for item in request if item["type"] == "function"}


def has_search(request):
    return any(item["type"] == "tool_search" for item in request)


async def run(model, guard):
    return await _invoke_loop(*_research_inputs(model, TOOLS, guard, "Research the question.", {"question": "Find evidence."}, ()))


@pytest.mark.asyncio
async def test_discoverable_tools_follow_guard_and_disappear_after_edit(monkeypatch):
    monkeypatch.delenv("RESEARCH_CANVAS_PROVIDER_TOOL_SEARCH", raising=False)
    staged = AIMessage(
        content=[{"type": "tool_search_output", "tools": [{"type": "function", "name": "read_market_closes"}]}],
        tool_calls=[{"id": "edit", "name": "edit_canvas", "args": {}}],
    )

    def finalize(messages):
        assistant = next(message for message in messages if isinstance(message, AIMessage))
        assert assistant.content == []
        assert assistant.tool_calls == staged.tool_calls
        assert isinstance(messages[-1], ToolMessage) and messages[-1].tool_call_id == "edit"
        return AIMessage(content="Done")

    model, requests = capture_model(monkeypatch, [staged, finalize])
    result = await run(model, research_guard())

    initial, final = requests
    assert has_search(initial)
    exposed = functions(initial)
    assert {name for name, definition in exposed.items() if definition.get("defer_loading")} == {
        "read_company_filings", "read_market_closes",
    }
    assert set(exposed) == {"read_company_filings", "read_market_closes", "write_todos", "edit_canvas"}
    assert not final
    assert result.content == "Done"
    assert not (read_market_closes.extras or {}).get("defer_loading")


@pytest.mark.asyncio
async def test_pending_sec_reread_is_immediate_alongside_collection(monkeypatch):
    monkeypatch.delenv("RESEARCH_CANVAS_PROVIDER_TOOL_SEARCH", raising=False)
    guard = research_guard(collection_available=True)
    guard.sec_rechecks["NVDA"] = ("read_company_filings", "NVDA")
    reread = AIMessage(content="", tool_calls=[{"id": "reread", "name": "read_company_filings", "args": {}}])

    @tool("read_company_filings")
    def replay() -> dict:
        """Repeat the original local filing request."""
        guard.mark_sec_rechecked("NVDA", ("read_company_filings", "NVDA"))
        return {"status": "ready"}

    model, requests = capture_model(monkeypatch, [reread, AIMessage(content="Verified")])
    await _invoke_loop(*_research_inputs(model, [replay, *TOOLS[1:]], guard, "Read again.", {}, ()))
    before, after = [functions(request) for request in requests]
    assert not before["read_company_filings"].get("defer_loading")
    assert not before["collect_missing_sec_filings"].get("defer_loading")
    assert before["read_market_closes"]["defer_loading"]
    assert after["read_company_filings"]["defer_loading"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("provider", "model_name", "enabled"), [
    ("oauth-proxy", "gpt-6.1-terra", "0"),
    ("oauth-proxy", "unverified-model", "1"),
    ("openai", "gpt-6.1-terra", "1"),
])
async def test_other_routes_keep_eager_tools(monkeypatch, provider, model_name, enabled):
    monkeypatch.setenv("RESEARCH_CANVAS_PROVIDER_TOOL_SEARCH", enabled)
    model, requests = capture_model(monkeypatch, [AIMessage(content="OK")], provider=provider, model_name=model_name)
    await run(model, research_guard())
    request, = requests
    assert not has_search(request)
    assert len(request) == 4
    assert all(not item.get("defer_loading") for item in request)


def bad_request(message):
    return BadRequestError(
        message,
        response=httpx.Response(400, request=httpx.Request("POST", "http://localhost/v1/responses")),
        body={"message": message},
    )


@pytest.mark.asyncio
async def test_explicit_rejection_falls_back_for_rest_of_turn(monkeypatch):
    monkeypatch.delenv("RESEARCH_CANVAS_PROVIDER_TOOL_SEARCH", raising=False)
    rejected = bad_request("This model does not support tool_search.")
    read = AIMessage(content="", tool_calls=[{"id": "lookup", "name": "read_market_closes", "args": {}}])
    model, requests = capture_model(monkeypatch, [rejected, read, AIMessage(content="Done")])
    guard = research_guard()
    await run(model, guard)
    assert [has_search(request) for request in requests] == [True, False, False]
    assert guard.reads == 1
    assert all(not item.get("defer_loading") for request in requests[1:] for item in request)


@pytest.mark.asyncio
async def test_unrelated_invalid_request_propagates_without_retry(monkeypatch):
    monkeypatch.delenv("RESEARCH_CANVAS_PROVIDER_TOOL_SEARCH", raising=False)
    model, requests = capture_model(monkeypatch, [bad_request("Malformed message input")])
    with pytest.raises(BadRequestError, match="Malformed message input"):
        await run(model, research_guard())
    assert len(requests) == 1


@pytest.mark.asyncio
async def test_search_only_turn_continues_until_local_tool_runs(monkeypatch):
    monkeypatch.delenv("RESEARCH_CANVAS_PROVIDER_TOOL_SEARCH", raising=False)
    search = AIMessage(content=[{"type": "tool_search_call", "id": "search_1", "status": "completed"}])
    read = AIMessage(content="", tool_calls=[{"id": "read", "name": "read_market_closes", "args": {}}])

    def inspect_history(messages):
        assert messages[-1] == search
        return read

    model, requests = capture_model(monkeypatch, [search, inspect_history, AIMessage(content="Retrieved")])
    guard = research_guard()
    assert (await run(model, guard)).content == "Retrieved"
    assert guard.reads == 1
    assert len(requests) == 3


@pytest.mark.asyncio
async def test_rejection_on_last_model_call_respects_turn_budget(monkeypatch):
    monkeypatch.setenv("RESEARCH_CANVAS_PROVIDER_TOOL_SEARCH", "1")
    monkeypatch.setattr(deep_research, "_MAX_MODEL_TURNS", 1)
    model, requests = capture_model(monkeypatch, [bad_request("Unsupported tool_search.")])
    with pytest.raises(deep_research.ResearchModelTurnLimit):
        await run(model, research_guard())
    assert len(requests) == 1
