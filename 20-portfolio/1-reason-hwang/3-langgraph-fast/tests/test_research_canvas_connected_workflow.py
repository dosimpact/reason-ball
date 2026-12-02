from dataclasses import replace

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from graph.identifiers import RESEARCH_CANVAS_COMMIT_NODE
from graph.primary_graphs.research_canvas_agent import workflow
from graph.primary_graphs.research_canvas_agent.deep_research import ResearchResult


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

    monkeypatch.setattr(workflow, "stage_draft_edits", stage)
    monkeypatch.setattr(workflow, "commit_draft_turn", commit)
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
