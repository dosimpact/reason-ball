import json

import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from graph.primary_graphs.research_canvas_agent.node import turn_execution
from graph.primary_graphs.research_canvas_agent.node.agent_runtime import (
    _CLI_PROMPT,
    selected_agent_runtime,
)
from graph.primary_graphs.research_canvas_agent.node.deep_research import research_brief
from graph.primary_graphs.research_canvas_agent.tools.editing.agent_edit_input import (
    AgentEditInput,
)
from graph.primary_graphs.research_canvas_agent.workflow import (
    build_research_canvas_agent,
)
from graph.provider import agy_acp, codex_cli


def test_runtime_setting_is_explicit(monkeypatch):
    monkeypatch.delenv("RESEARCH_CANVAS_AGENT_RUNTIME", raising=False)
    assert selected_agent_runtime() is None
    for value in ["codex-cli", "agy-acp"]:
        monkeypatch.setenv("RESEARCH_CANVAS_AGENT_RUNTIME", value)
        assert selected_agent_runtime() == value
    monkeypatch.setenv("RESEARCH_CANVAS_AGENT_RUNTIME", "unknown")
    with pytest.raises(ValueError, match="RESEARCH_CANVAS_AGENT_RUNTIME"):
        selected_agent_runtime()


@pytest.mark.asyncio
@pytest.mark.parametrize(("mode", "module", "entrypoint"), [
    ("codex-cli", codex_cli, "run_codex_cli"),
    ("agy-acp", agy_acp, "run_agy_acp"),
])
async def test_graph_runs_selected_agent_with_real_mcp_and_stages_evidence(monkeypatch, mode, module, entrypoint):
    monkeypatch.setenv("RESEARCH_CANVAS_AGENT_RUNTIME", mode)

    def forbid_legacy_model():
        pytest.fail("CLI mode attempted to create a legacy model")

    monkeypatch.setattr(turn_execution.ModelSettings, "from_env", forbid_legacy_model)

    async def run(request):
        assert "가격 조회" in request.prompt
        async with (
            streamable_http_client(request.endpoint.url) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            catalog = await session.call_tool("canvas_prompt_catalog", {"action": "list"})
            assert not catalog.isError
            assert {"type": "directory", "path": "filings"} in json.loads(catalog.content[0].text)["entries"]
            closing = await session.call_tool("read_market_closes", {"ticker": "NVDA"})
            assert not closing.isError, closing.content
            evidence = json.loads(closing.content[0].text)
            edit = await session.call_tool("edit_canvas", {"operations": [{
                "kind": "create", "instruction": "가격 조회 결과 표", "observationIds": [evidence["observationId"]],
                "panels": [{"type": "observation", "title": "종가 근거", "observation_id": evidence["observationId"],
                            "plot": "table", "category": "date", "value_fields": ["close"]}],
            }]})
            assert not edit.isError, edit.content
            assert json.loads(edit.content[0].text)["status"] == "staged"
        return "종가 123.45 USD"

    async def reader(query):
        assert query.ticker == "NVDA"
        return {"currency": "USD", "source": "test prices", "bars": [{"time": "2026-12-01", "close": 123.45}]}

    async def stage(document, edits, ids):
        assert edits[0]["kind"] == "create"
        patch = edits[0]["patches"][0]
        assert "123.45" in patch["program"]
        return {**document, "program": patch["program"], "blocks": [{"id": "new"}]}

    async def validate(program):
        assert "123.45" in program
        return []

    monkeypatch.setattr(module, entrypoint, run)
    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    graph = build_research_canvas_agent(canvas_agent=research_brief, reader=reader, validator=validate)
    events = [item async for item in graph.astream(
        {"question": "가격 조회 결과를 표로 표시"}, stream_mode=["custom", "values"],
    )]
    label = "Codex CLI" if mode == "codex-cli" else "Antigravity ACP"
    assert any(channel == "custom" and event.get("message", "").startswith(label) for channel, event in events)
    output = next(value for channel, value in reversed(events) if channel == "values")
    assert output["result"]["answer"] == "종가 123.45 USD"
    assert "123.45" in output["result"]["patches"][0]["program"]


def test_documented_runtime_price_edit_matches_tool_schema():
    example = _CLI_PROMPT.split("```json\n", 1)[1].split("\n```", 1)[0]
    edit = AgentEditInput.model_validate_json(example)
    price, rsi = edit.operations[0].panels
    assert price.query("NVDA").count == rsi.query("NVDA").count == 63
    indicator, = json.loads(rsi.query("NVDA").instances)
    assert indicator["parameters"]["timeperiod"] == 14


@pytest.mark.asyncio
async def test_answer_only_agent_can_render_inline_but_cannot_mutate_a_draft(monkeypatch):
    monkeypatch.setenv("RESEARCH_CANVAS_AGENT_RUNTIME", "agy-acp")

    async def run(request):
        assert '"answerOnly": true' in request.prompt
        context = next(json.loads(line) for line in request.prompt.splitlines() if line.startswith('{"question":'))
        references = context["canvas"]["references"]
        assert len(references) == 1 and "원래 내용" in references[0]["program"]
        async with (
            streamable_http_client(request.endpoint.url) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            panels = [{"type": "prose", "title": "조건", "visualization": "고정된 가정"}]
            requested = {"kind": "create", "panels": panels}
            rejected = await session.call_tool("edit_canvas", {"operations": [requested]})
            assert json.loads(rejected.content[0].text)["code"] == "answer_only"
            inline = {**requested, "destination": "inline"}
            accepted = await session.call_tool("edit_canvas", {"operations": [inline]})
            assert json.loads(accepted.content[0].text)["destination"] == "inline"
        return "채팅에 표시했습니다."

    async def validate(program):
        return []

    async def reject_mutation(*args):
        pytest.fail("Answer-only mode attempted to stage a draft mutation")

    monkeypatch.setattr(agy_acp, "run_agy_acp", run)
    monkeypatch.setattr(turn_execution, "stage_draft_edits", reject_mutation)
    graph = build_research_canvas_agent(canvas_agent=research_brief, validator=validate)
    output = await graph.ainvoke({
        "question": "채팅에 설명해 줘", "contextMode": "answer", "selectedIds": ["note"],
        "blocks": [{"id": "note", "title": "메모", "program": 'root = Text("원래 내용")'}],
        "canvas": [{"id": "note", "title": "메모"}],
    })
    assert output["result"]["patches"] == []
    assert "고정된 가정" in output["result"]["inlineChatProgram"]


@pytest.mark.asyncio
async def test_stateless_turn_emits_all_applicable_patches():
    from graph.primary_graphs.research_canvas_agent.node.edit_batch import (
        stage_edit_batch,
    )

    async def generate(operation, candidate, sources, evidence, rendered_prices):
        return {"patches": [operation["instruction"]]}

    async def validate(candidate, edits, selected):
        return candidate

    operations = [{"kind": "create", "instruction": title} for title in ["첫 블록", "둘째 블록"]]
    document = {"blocks": [{"id": "first"}]}
    options = {"generate": generate, "validate": validate, "turn_id": None, "patches_only": True}
    batch = await stage_edit_batch(document, operations, {}, **options)
    assert batch.preview == ["첫 블록", "둘째 블록"]
    with pytest.raises(ValueError, match="저장된 캔버스"):
        await stage_edit_batch(document, [{"kind": "delete", "blockIds": ["first"]}], {}, **options)
