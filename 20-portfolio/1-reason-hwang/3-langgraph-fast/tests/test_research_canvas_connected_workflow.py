from contextlib import contextmanager
from dataclasses import replace

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from graph.identifiers import RESEARCH_CANVAS_COMMIT_NODE
from graph.primary_graphs.research_canvas_agent import workflow
from graph.primary_graphs.research_canvas_agent.node import commit_turn as commit_node
from graph.primary_graphs.research_canvas_agent.node import turn_execution
from graph.primary_graphs.research_canvas_agent.node.deep_research import (
    ResearchResult,
)


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["complete", "split", "interrupted"])
async def test_connected_agent_commits_only_a_completed_edit_batch(monkeypatch, outcome):
    document = {
        "id": "draft", "title": "참고 메모", "ticker": "",
        "program": 'root = Col([note, reference])\nnote = Card([Markdown("회의의 결론은 투자 보류")])\nreference = Card([Text("참고")])',
        "blocks": [
            {"id": name, "declaration": name, "title": name, "pinned": False,
             "layout": {"x": 0, "y": index, "w": 24, "h": 10}}
            for index, name in enumerate(("note", "reference"))
        ],
        "conversation": [],
    }
    candidate = {**document, "program": document["program"].replace("[note, reference]", "[reference, note]")}
    move = {"kind": "move", "blockId": "note", "direction": "down"}
    commits = []

    async def stage(source, edits, selected_ids):
        assert source == document
        assert edits == [move]
        assert selected_ids == ["note"]
        return candidate

    async def commit(source, patches, selected_ids, turn):
        assert patches == []
        assert selected_ids == ["note"]
        assert turn["activities"] == [{"type": "todos", "todos": [
            {"content": "메모 이동", "status": "completed"},
        ]}]
        commits.append(source)
        return {**source, "conversation": [turn]}

    async def orchestrate(model, question, ticker, read, status, *, canvas, stage_canvas_edit, writer):
        assert "회의의 결론은 투자 보류" in canvas["references"][0]["program"]
        assert (await stage_canvas_edit([move], {}))["status"] == "staged"
        result = ResearchResult("참고 메모를 옮겼습니다.", {})
        if outcome == "split":
            assert (await stage_canvas_edit([move], {}))["status"] == "rejected"
        writer({"type": "todos", "todos": [{"content": "메모 이동", "status": "in_progress"}]})
        writer({"type": "todos", "todos": [{"content": "메모 이동", "status": "completed"}]})
        return replace(result, completed=False) if outcome == "interrupted" else result

    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    monkeypatch.setattr(commit_node, "commit_draft_turn", commit)
    graph = workflow.build_research_canvas_agent(
        model=object(), canvas_agent=orchestrate,
    ).builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": outcome}}
    await graph.aupdate_state(
        config, {"canvasDocument": document, "canvasRevision": 1},
        as_node=RESEARCH_CANVAS_COMMIT_NODE,
    )
    payload = {
        "question": "선택한 메모를 한 칸 아래로 옮겨 줘.", "selectedIds": ["note"],
        "contextMode": "auto", "expectedRevision": 1, "turnId": "connected-turn",
    }
    if outcome == "interrupted":
        with pytest.raises(ValueError, match="마치지 못했습니다"):
            await graph.ainvoke(payload, config)
        assert commits == []
        assert (await graph.aget_state(config)).values["canvasDocument"] == document
    else:
        output = await graph.ainvoke(payload, config)
        assert output["canvasRevision"] == 2
        assert commits == [candidate if outcome == "complete" else document]
        if outcome == "split":
            assert "적용하지 못했습니다" in output["canvasDocument"]["conversation"][0]["answer"]


@pytest.mark.asyncio
@pytest.mark.parametrize("completed", [True, False])
async def test_reasoning_summary_streams_and_persists_only_for_completed_turn(monkeypatch, completed):
    document = {
        "id": "draft", "title": "원유 시장", "ticker": "", "program": 'root = Col([Text("시장 개요")])',
        "blocks": [],
        "conversation": [{
            "id": "previous", "question": "이전 질문", "answer": "이전 답변",
            "reasoningSummary": "이전 추론 요약",
        }],
    }
    publish = None
    first = "분석에 필요한 자료를 확인합니다."
    final = f"{first}\n가격과 관측월을 비교합니다."
    next_summary = "조회된 결과를 토대로 답변을 준비합니다."
    before = {"type": "status", "message": "자료를 준비합니다."}
    after = {"type": "status", "message": "관측값을 검색했습니다."}
    tool = {"id": "tool-1", "name": "read_market_closes", "status": "complete"}
    tool_event = {"type": "status", "message": "조회 완료", "activity": tool}

    def summary_event(activity_id, text):
        return {"type": "reasoning_summary", "id": activity_id, "summary": text}

    @contextmanager
    def capture(on_summary):
        nonlocal publish
        publish = on_summary
        try:
            yield
        finally:
            publish = None

    async def orchestrate(*args, canvas, writer, **kwargs):
        assert publish is not None
        assert canvas["history"] == [
            {"role": "user", "text": "이전 질문"},
            {"role": "assistant", "text": "이전 답변"},
        ]
        writer(before)
        publish("reasoning-1", first)
        writer(tool_event)
        publish("reasoning-1", final)
        writer(after)
        publish("reasoning-2", next_summary)
        return ResearchResult("관측값을 확인했습니다.", {}, completed=completed)

    async def commit(source, patches, selected_ids, turn):
        assert publish is None
        return {**source, "conversation": [*source["conversation"], turn]}

    monkeypatch.setattr(commit_node, "capture_reasoning_summaries", capture)
    monkeypatch.setattr(commit_node, "commit_draft_turn", commit)
    graph = workflow.build_research_canvas_agent(
        model=object(), canvas_agent=orchestrate,
    ).builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "reasoning-summary"}}
    await graph.aupdate_state(
        config, {"canvasDocument": document, "canvasRevision": 1},
        as_node=RESEARCH_CANVAS_COMMIT_NODE,
    )
    payload = {
        "question": "자료를 분석해 주세요.", "contextMode": "auto",
        "expectedRevision": 1, "turnId": "reasoning-summary-turn",
    }
    events = []

    async def stream():
        async for event in graph.astream(payload, config, stream_mode="custom"):
            events.append(event)

    if completed:
        await stream()
        assert events[-1] == {"type": "done"}
    else:
        with pytest.raises(ValueError, match="마치지 못했습니다"):
            await stream()
        assert not any(event["type"] == "done" for event in events)
    assert [event for event in events if event["type"] in ("status", "reasoning_summary")] == [
        before,
        summary_event("reasoning-1", first),
        tool_event,
        summary_event("reasoning-1", final),
        after,
        summary_event("reasoning-2", next_summary),
    ]
    saved = (await graph.aget_state(config)).values
    if completed:
        conversation = saved["canvasDocument"]["conversation"]
        assert saved["canvasRevision"] == 2
        assert conversation[0] == document["conversation"][0]
        assert "reasoningSummary" not in conversation[1]
        assert conversation[1]["activities"] == [
            before,
            summary_event("reasoning-1", final),
            {"type": "tool", **tool},
            after,
            summary_event("reasoning-2", next_summary),
        ]
        assert conversation[1]["answer"] == "관측값을 확인했습니다."
    else:
        assert saved["canvasRevision"] == 1
        assert saved["canvasDocument"] == document
