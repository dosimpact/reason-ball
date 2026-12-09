import asyncio
import json
from importlib import import_module

import httpx
import pytest
from fastapi import FastAPI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from graph.identifiers import (
    LEGACY_RESEARCH_CANVAS_GRAPH_ID,
    RESEARCH_CANVAS_COMMIT_NODE,
    RESEARCH_CANVAS_GRAPH_ID,
    RESEARCH_CANVAS_PREPARE_NODE,
)
from graph.primary_graphs.research_canvas_agent import workflow
from graph.primary_graphs.research_canvas_agent.conversation import (
    conversation_channels,
)
from graph.primary_graphs.research_canvas_agent.node import commit_turn as commit_node
from graph.primary_graphs.research_canvas_agent.state import (
    ResearchCanvasInput,
    ResearchCanvasState,
)
from server.graph_registry import GraphRegistry
from server.research_canvas import drafts
from server.run_manager import RunManager, prepare_canvas_run
from server.runs.runtime import Runtime


@pytest.mark.asyncio
async def test_concurrent_patches_commit_only_one_revision(monkeypatch: pytest.MonkeyPatch) -> None:
    barrier = asyncio.Barrier(2)

    async def validate(document: dict) -> dict:
        # Both requests must read revision zero before either can write.
        await barrier.wait()
        return document

    runtime = Runtime()
    saver = InMemorySaver()
    registry = GraphRegistry(saver, graphs={
        RESEARCH_CANVAS_GRAPH_ID: workflow.research_canvas_agent.builder.compile(checkpointer=saver),
    })
    runtime.manager = RunManager(runtime, registry)
    thread = await runtime.create_thread_persisted({"graph_id": RESEARCH_CANVAS_GRAPH_ID})
    monkeypatch.setattr(drafts, "runtime", runtime)
    monkeypatch.setattr(drafts, "validate_draft_document", validate)
    app = FastAPI()
    app.include_router(drafts.router)
    path = f"/research-canvas/drafts/{thread['thread_id']}"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://testserver",
    ) as client:
        async def patch(title: str) -> httpx.Response:
            return await client.patch(path, json={
                "expectedRevision": 0,
                "changes": {
                    "id": "concurrent-draft", "title": title, "blocks": [], "conversation": [],
                    "state": {"$ticker": "NVDA" if title == "First" else "MSFT"},
                },
            })

        responses = await asyncio.wait_for(asyncio.gather(patch("First"), patch("Second")), timeout=5)
        winner, conflict = sorted(responses, key=lambda response: response.status_code)
        assert winner.status_code == 200
        assert winner.json()["revision"] == 1
        assert conflict.status_code == 409
        assert conflict.json()["detail"]["code"] == "canvas_revision_conflict"
        assert conflict.json()["detail"]["revision"] == 1
        saved = await client.get(path)
        assert saved.headers["Cache-Control"] == "no-store"
        assert saved.json() == winner.json()
        saved_document = saved.json()["document"]
        assert "ticker" not in saved_document
        assert saved_document["state"]["$ticker"] == ("NVDA" if saved_document["title"] == "First" else "MSFT")


@pytest.mark.asyncio
@pytest.mark.parametrize("state", [None, {"$ticker": "TSLA", "$peer": "AMD"}])
async def test_legacy_ticker_normalizes_on_read_and_accepts_state_only_patch(monkeypatch, state):
    async def validate(document):
        assert "ticker" not in document
        return document

    runtime = Runtime()
    saver = InMemorySaver()
    graph = workflow.research_canvas_agent.builder.compile(checkpointer=saver)
    runtime.manager = RunManager(runtime, GraphRegistry(saver, graphs={RESEARCH_CANVAS_GRAPH_ID: graph}))
    thread = await runtime.create_thread_persisted({"graph_id": RESEARCH_CANVAS_GRAPH_ID})
    tid = thread["thread_id"]
    config = {"configurable": {"thread_id": tid}}
    legacy = {"id": "legacy-ticker", "title": "Saved canvas", "ticker": "NVDA", "blocks": [], "conversation": []}
    if state is not None:
        legacy["state"] = state
    await graph.aupdate_state(
        config, {"canvasDocument": legacy, "canvasRevision": 3}, as_node=RESEARCH_CANVAS_COMMIT_NODE,
    )
    monkeypatch.setattr(drafts, "runtime", runtime)
    monkeypatch.setattr(drafts, "validate_draft_document", validate)
    app = FastAPI()
    app.include_router(drafts.router)
    path = f"/research-canvas/drafts/{tid}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://testserver") as client:
        read = await client.get(path)
        assert read.status_code == 200
        assert read.json()["revision"] == 3
        assert "ticker" not in read.json()["document"]
        assert read.json()["document"]["state"] == {**(state or {}), "$ticker": "NVDA"}
        assert (await graph.aget_state(config)).values["canvasDocument"] == legacy

        bindings = {"$ticker": "MSFT", "$peer": "AMD"}
        patch = await client.patch(path, json={"expectedRevision": 3, "changes": {"state": bindings}})
        assert patch.status_code == 200
        assert patch.json()["revision"] == 4
        assert patch.json()["document"]["state"] == bindings
        stored = (await graph.aget_state(config)).values["canvasDocument"]
        assert stored == {key: value for key, value in patch.json()["document"].items() if key != "conversation"}
        assert "ticker" not in stored
        assert (await client.get(path)).json() == patch.json()

        cleared = await client.patch(path, json={"expectedRevision": 4, "changes": {"state": None}})
        assert cleared.status_code == 200
        assert "state" not in cleared.json()["document"]


@pytest.mark.asyncio
@pytest.mark.parametrize("interrupted", [False, True])
async def test_legacy_checkpoint_restores_and_accepts_a_new_turn(monkeypatch, interrupted):
    async def validate(document):
        return document

    async def commit(source, patches, selected_ids, turn, *, operation):
        assert patches == []
        assert selected_ids == ["note"]
        assert operation == {"kind": "delete", "blockIds": ["note"]}
        return {
            **source,
            "blocks": [],
            "program": "",
            "conversation": [*source["conversation"], turn],
        }

    saver = InMemorySaver()
    legacy = StateGraph(ResearchCanvasState, input_schema=ResearchCanvasInput)
    legacy.add_node("build_desk", lambda _: {})
    legacy.add_edge(START, "build_desk")
    legacy.add_edge("build_desk", END)
    old_graph = legacy.compile(checkpointer=saver)
    new_graph = workflow.build_research_canvas_agent(model=object()).builder.compile(checkpointer=saver)
    runtime = Runtime()
    registry = GraphRegistry(saver, graphs={LEGACY_RESEARCH_CANVAS_GRAPH_ID: new_graph})
    runtime.manager = RunManager(runtime, registry)
    thread = await runtime.create_thread_persisted({"graph_id": LEGACY_RESEARCH_CANVAS_GRAPH_ID})
    tid = thread["thread_id"]
    config = {"configurable": {"thread_id": tid}}
    document = {
        "id": "legacy-draft", "threadId": tid, "title": "Saved canvas", "ticker": "",
        "program": 'root = Col([note])\nnote = Card([Text("Saved note")])',
        "blocks": [{
            "id": "note", "declaration": "note", "title": "Saved note",
            "layout": {"x": 0, "y": 0, "w": 24, "h": 4},
        }],
        "conversation": [{"id": "earlier", "question": "Earlier question", "status": "complete"}],
    }
    await old_graph.aupdate_state(
        config, {"canvasDocument": document, "canvasRevision": 4}, as_node="build_desk",
    )
    if interrupted:
        await old_graph.ainvoke({"question": "Interrupted request"}, config, interrupt_before=["build_desk"])
        assert (await old_graph.aget_state(config)).next == ("build_desk",)

    monkeypatch.setattr(drafts, "runtime", runtime)
    monkeypatch.setattr(drafts, "validate_draft_document", validate)
    monkeypatch.setattr(commit_node, "commit_draft_turn", commit)
    app = FastAPI()
    app.include_router(drafts.router)
    path = f"/research-canvas/drafts/{tid}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://testserver") as client:
        restored = await client.get(path)
        assert restored.status_code == 200
        assert restored.json() == {"document": {key: value for key, value in document.items() if key != "ticker"}, "revision": 4}

        result = await new_graph.ainvoke({
            "question": "선택한 블록 삭제해줘", "selectedIds": ["note"],
            "expectedRevision": 4, "turnId": "new-turn",
        }, config)
        saved = await client.get(path)
        assert saved.status_code == 200
        assert saved.json()["revision"] == 5
        assert "conversation" not in result["canvasDocument"]
        assert [turn["id"] for turn in saved.json()["document"]["conversation"]] == ["earlier", "new-turn"]
        assert [message.id for message in result["messages"]] == ["earlier:user", "new-turn:user", "new-turn:assistant"]
        assert saved.json()["document"]["blocks"] == []

        patched = await client.patch(path, json={"expectedRevision": 5, "changes": {"title": "Retitled"}})
        assert patched.status_code == 200
        assert patched.json()["revision"] == 6
        assert patched.json()["document"]["title"] == "Retitled"
        assert patched.json()["document"]["conversation"] == saved.json()["document"]["conversation"]
        assert (await new_graph.aget_state(config)).next == ()


@pytest.mark.asyncio
@pytest.mark.parametrize("flag", ["interrupt_before", "interrupt_after"])
@pytest.mark.parametrize("nodes", [["build_desk"], "build_desk", "*"])
async def test_legacy_interrupt_flags_keep_the_turn_boundary(monkeypatch, flag, nodes):
    async def commit(source, patches, selected_ids, turn):
        return {**source, "conversation": [turn]}

    monkeypatch.setattr(commit_node, "commit_draft_turn", commit)
    graph = workflow.build_research_canvas_agent(model=object()).builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "legacy-interrupt"}}
    document = {"id": "draft", "title": "Saved canvas", "ticker": "", "blocks": [], "conversation": []}
    await graph.aupdate_state(
        config, {"canvasDocument": document, "canvasRevision": 1}, as_node=RESEARCH_CANVAS_COMMIT_NODE,
    )
    payload = {
        flag: nodes,
        "input": {"question": "선택한 블록 삭제해줘", "expectedRevision": 1, "turnId": "turn"},
    }
    assert prepare_canvas_run("unrelated_graph", payload, None) == payload
    run = prepare_canvas_run(RESEARCH_CANVAS_GRAPH_ID, payload, None)
    await graph.ainvoke(run["input"], config, **{flag: run[flag]})
    snapshot = await graph.aget_state(config)
    if flag == "interrupt_before":
        assert snapshot.next == (RESEARCH_CANVAS_PREPARE_NODE,)
        assert snapshot.values["canvasRevision"] == 1
        assert snapshot.values["canvasDocument"] == document
    else:
        assert snapshot.next == ()
        assert snapshot.values["canvasRevision"] == 2
        assert "conversation" not in snapshot.values["canvasDocument"]
        assert list(snapshot.values["turnMetadata"]) == ["turn"]


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_saved_run_projects_legacy_response_without_checkpoint_result(monkeypatch, stream):
    runs = import_module("server.runs.router")
    assistants = import_module("server.assistants.router")

    async def commit(source, patches, selected_ids, turn):
        return {**source, "conversation": [*source["conversation"], turn]}

    saver = InMemorySaver()
    graph = workflow.build_research_canvas_agent(model=object()).builder.compile(checkpointer=saver)
    runtime = Runtime()
    registry = GraphRegistry(saver, graphs={RESEARCH_CANVAS_GRAPH_ID: graph})
    runtime.manager = RunManager(runtime, registry)
    monkeypatch.setattr(assistants, "_graph_schemas", registry.schemas())
    tid = (await runtime.create_thread_persisted({"graph_id": RESEARCH_CANVAS_GRAPH_ID}))["thread_id"]
    config = {"configurable": {"thread_id": tid}}
    historical = {"id": "prior", "question": "historical question", "answer": "historical answer"}
    canonical = {
        "id": "prior", "question": "canonical question", "answer": "canonical answer",
        "selectedBlocks": [{"id": "old", "title": "Original title"}],
        "inlineChatProgram": 'root = Text("inline")', "inlineChatState": {"$size": 12},
        "activities": [{"type": "status", "message": "Completed lookup"}],
    }
    await graph.aupdate_state(
        config, {
            "canvasDocument": {"id": "draft", "title": "Canvas", "blocks": [], "conversation": [historical]},
            "canvasRevision": 1,
            "result": {"answer": "old saved result"},
            **conversation_channels([canonical]),
        }, as_node=RESEARCH_CANVAS_COMMIT_NODE,
    )
    monkeypatch.setattr(commit_node, "commit_draft_turn", commit)
    monkeypatch.setattr(runs, "runtime", runtime)
    monkeypatch.setattr(drafts, "runtime", runtime)
    monkeypatch.setattr(drafts, "validate_draft_document", _copy_draft)
    app = FastAPI()
    app.include_router(runs.router)
    app.include_router(drafts.router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as client:
        path = f"/research-canvas/drafts/{tid}"
        before = (await client.get(path)).json()
        assert before["document"]["conversation"] == [canonical]
        run_path = f"/threads/{tid}/runs"
        payload = {
            "assistant_id": RESEARCH_CANVAS_GRAPH_ID,
            "input": {"question": "선택한 블록 삭제해줘", "expectedRevision": 1, "turnId": "reconnect"},
            "stream_mode": ["custom", "values", "updates", "debug", "tasks", "checkpoints"] if stream else ["custom"],
        }
        response = await client.post(f"{run_path}/{'stream' if stream else 'wait'}", json=payload)
        assert response.status_code == 200, response.text
        assert "pendingCanvasTurn" not in response.text
        assert "canvasTurnRuntime" not in response.text
        if stream:
            entries = []
            for record in response.text.strip().split("\n\n"):
                lines = record.splitlines()
                mode = next((line[7:] for line in lines if line.startswith("event: ")), None)
                data = next((line[6:] for line in lines if line.startswith("data: ")), None)
                if mode and data:
                    entries.append((mode, json.loads(data)))
            assert [event["type"] for mode, event in entries if mode == "custom"] == ["answer", "done"]
            result = next(event for mode, event in reversed(entries) if mode == "values" and event.get("canvasRevision") == 2)
        else:
            result = response.json()
        assert result["canvasRevision"] == 2
        assert [turn["id"] for turn in result["canvasDocument"]["conversation"]] == ["prior", "reconnect"]
        assert result["result"] == {
            "patches": [], "inlineChatProgram": None, "answer": result["canvasDocument"]["conversation"][-1]["answer"],
        }
        saved = (await client.get(path)).json()
        assert saved["document"]["conversation"] == result["canvasDocument"]["conversation"]
        stored = (await graph.aget_state(config)).values
        assert stored.get("result") is None
        assert "conversation" not in stored["canvasDocument"]
        assert [message.id for message in stored["messages"]] == [
            "prior:user", "prior:assistant", "reconnect:user", "reconnect:assistant",
        ]
        assert all("question" not in meta and "answer" not in meta for meta in stored["turnMetadata"].values())
        assert stored["turnMetadata"]["prior"]["inlineChatState"] == {"$size": 12}

        payload["input"]["expectedRevision"] = 2
        await client.post(f"{run_path}/wait", json=payload)
        assert (await client.get(path)).json() == saved

        edited = [{**canonical, "inlineChatState": {"$size": 15}}, saved["document"]["conversation"][1]]
        changed = await client.patch(path, json={"expectedRevision": 2, "changes": {"conversation": edited}})
        assert changed.json()["document"]["conversation"] == edited
        raw = (await graph.aget_state(config)).values
        assert raw["messages"] == stored["messages"]
        assert raw["turnMetadata"]["prior"]["inlineChatState"] == {"$size": 15}


async def _copy_draft(document):
    return document


@pytest.mark.asyncio
async def test_research_loop_is_visible_and_commit_resumes_from_staged_turn(monkeypatch):
    async def commit(source, patches, selected_ids, turn):
        commits.append(turn["id"])
        return {**source, "conversation": [turn]}

    commits = []
    monkeypatch.setattr(commit_node, "commit_draft_turn", commit)
    graph = workflow.build_research_canvas_agent(model=object()).builder.compile(checkpointer=InMemorySaver())
    expanded = graph.get_graph(xray=True)
    assert {"SkillsMiddleware.before_agent", "SkillsMiddleware.before_model", "prepare_research", "model",
            "TodoListMiddleware.after_model", "tools", "finalize_research", "commit_turn"} <= expanded.nodes.keys()
    assert {"execute_turn", "run_specialized_turn", "respond_without_draft", "answer_canvas",
            "apply_canvas_layout"}.isdisjoint(expanded.nodes)
    assert not list(graph.get_subgraphs())
    edges = {(edge.source, edge.target) for edge in expanded.edges}
    assert ("tools", "model") in edges
    assert {source for source, target in edges if target == RESEARCH_CANVAS_COMMIT_NODE} == {"finalize_research"}

    config = {"configurable": {"thread_id": "pause-before-commit"}}
    document = {"id": "draft", "title": "Saved canvas", "ticker": "", "blocks": [], "conversation": []}
    await graph.aupdate_state(
        config, {"canvasDocument": document, "canvasRevision": 1}, as_node=RESEARCH_CANVAS_COMMIT_NODE,
    )
    output = await graph.ainvoke(
        {"question": "선택한 블록 삭제해줘", "expectedRevision": 1, "turnId": "turn"},
        config, interrupt_before=[RESEARCH_CANVAS_COMMIT_NODE],
    )
    staged = await graph.aget_state(config)
    assert staged.next == (RESEARCH_CANVAS_COMMIT_NODE,)
    assert staged.values["pendingCanvasTurn"]
    assert "pendingCanvasTurn" not in output
    assert "pendingCanvasTurn" not in RunManager.snapshot_document(staged, "pause-before-commit")["values"]
    assert staged.values["canvasRevision"] == 1
    assert not commits

    await graph.ainvoke(None, config)
    committed = await graph.aget_state(config)
    assert committed.values["pendingCanvasTurn"] is None
    assert committed.values["canvasRevision"] == 2
    assert commits == ["turn"]


@pytest.mark.asyncio
async def test_checkpoint_at_legacy_commit_rebuilds_missing_staging_once(monkeypatch):
    commits = []

    async def commit(source, patches, selected_ids, turn):
        commits.append(turn["id"])
        return {**source, "conversation": [turn]}

    monkeypatch.setattr(commit_node, "commit_draft_turn", commit)
    saver = InMemorySaver()
    legacy = StateGraph(ResearchCanvasState, input_schema=ResearchCanvasInput)
    legacy.add_node(RESEARCH_CANVAS_PREPARE_NODE, lambda _: {})
    legacy.add_node(RESEARCH_CANVAS_COMMIT_NODE, lambda _: {})
    legacy.add_edge(START, RESEARCH_CANVAS_PREPARE_NODE)
    legacy.add_edge(RESEARCH_CANVAS_PREPARE_NODE, RESEARCH_CANVAS_COMMIT_NODE)
    legacy.add_edge(RESEARCH_CANVAS_COMMIT_NODE, END)
    old_graph = legacy.compile(checkpointer=saver)
    config = {"configurable": {"thread_id": "legacy-checkpoint-at-commit"}}
    await old_graph.aupdate_state(
        config, {"canvasRevision": 1, "canvasDocument": {"blocks": [], "conversation": []}},
        as_node=RESEARCH_CANVAS_COMMIT_NODE,
    )
    await old_graph.ainvoke(
        {"question": "선택한 블록 삭제해줘", "expectedRevision": 1, "turnId": "turn"},
        config, interrupt_before=[RESEARCH_CANVAS_COMMIT_NODE],
    )
    paused = await old_graph.aget_state(config)
    assert paused.next == (RESEARCH_CANVAS_COMMIT_NODE,)
    assert "pendingCanvasTurn" not in paused.values

    graph = workflow.build_research_canvas_agent(model=object()).builder.compile(checkpointer=saver)
    await graph.ainvoke(None, config)
    saved = await graph.aget_state(config)
    assert saved.values["canvasRevision"] == 2
    assert commits == ["turn"]


@pytest.mark.asyncio
@pytest.mark.parametrize("flag", ["interrupt_before", "interrupt_after"])
async def test_previous_execute_turn_interrupt_name_preserves_staging_boundary(monkeypatch, flag):
    async def commit(source, patches, selected_ids, turn):
        return {**source, "conversation": [turn]}

    monkeypatch.setattr(commit_node, "commit_draft_turn", commit)
    graph = workflow.build_research_canvas_agent(model=object()).builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "previous-execute-interrupt"}}
    await graph.aupdate_state(
        config, {"canvasRevision": 1, "canvasDocument": {"blocks": [], "conversation": []}},
        as_node=RESEARCH_CANVAS_COMMIT_NODE,
    )
    run = prepare_canvas_run(RESEARCH_CANVAS_GRAPH_ID, {
        flag: ["execute_turn"],
        "input": {"question": "선택한 블록 삭제해줘", "expectedRevision": 1, "turnId": "turn"},
    }, None)
    await graph.ainvoke(run["input"], config, **{flag: run[flag]})
    snapshot = await graph.aget_state(config)
    assert snapshot.values["canvasRevision"] == 1
    if flag == "interrupt_after":
        assert snapshot.next == (RESEARCH_CANVAS_COMMIT_NODE,)
        assert snapshot.values["pendingCanvasTurn"]
    else:
        assert snapshot.next == ("SkillsMiddleware.before_agent",)
        assert snapshot.values["pendingCanvasTurn"] is None
    await graph.ainvoke(None, config)
    assert (await graph.aget_state(config)).values["canvasRevision"] == 2


@pytest.mark.asyncio
async def test_flat_loop_reaches_research_model_budget_before_graph_recursion_limit():
    from langchain_core.language_models.fake_chat_models import (
        FakeMessagesListChatModel,
    )
    from langchain_core.messages import AIMessage

    class RepeatedToolModel(FakeMessagesListChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    model = RepeatedToolModel(responses=[
        AIMessage(content="", tool_calls=[{"name": "list_fred_series", "id": f"fred-{i}", "args": {}}])
        for i in range(13)
    ])
    exported = workflow.build_research_canvas_agent(model=model, canvas_agent=workflow.research_brief)
    graph = exported.builder.compile(checkpointer=InMemorySaver()).with_config(exported.config)
    config = {"configurable": {"thread_id": "flat-loop-limit"}}
    await graph.aupdate_state(
        config, {"canvasRevision": 1, "canvasDocument": {"blocks": [], "conversation": []}},
        as_node=RESEARCH_CANVAS_COMMIT_NODE,
    )
    with pytest.raises(ValueError, match="마치지 못했습니다"):
        await graph.ainvoke({"question": "분석 가능한 자료를 조사해 주세요.", "turnId": "turn", "expectedRevision": 1}, config)
    assert model.i == 12
    assert (await graph.aget_state(config)).values["canvasRevision"] == 1
