import json
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from graph.identifiers import RESEARCH_CANVAS_COMMIT_NODE
from graph.primary_graphs.research_canvas_agent import workflow
from graph.primary_graphs.research_canvas_agent.conversation import project_conversation
from graph.primary_graphs.research_canvas_agent.node import commit_turn as commit_node
from graph.primary_graphs.research_canvas_agent.node import execute_turn as execute_node
from graph.primary_graphs.research_canvas_agent.node import turn_execution
from graph.primary_graphs.research_canvas_agent.node.deep_research import (
    ResearchResult,
)
from graph.subgraph.openui_output.workflow import GeneratedUI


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
        initial = await stage_canvas_edit([move], {})
        assert initial["status"] == "staged"
        result = ResearchResult("참고 메모를 옮겼습니다.", {})
        if outcome == "split":
            repeated = await stage_canvas_edit([move], {})
            assert repeated["status"] == "staged"
            assert repeated["alreadyStaged"] is True
            assert repeated["operations"] == initial["operations"]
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
        assert commits == [candidate]
        assert "conversation" not in output["canvasDocument"]
        assert project_conversation(output)[0]["answer"] == "참고 메모를 옮겼습니다."


@pytest.mark.asyncio
@pytest.mark.parametrize("reject", [False, True])
async def test_connected_edits_target_nested_blocks_outside_selected_references(monkeypatch, reject):
    document = {
        "id": "draft", "title": "비교", "ticker": "",
        "program": ('root = Col([reference, group])\nreference = Card([Title("참고 제목"), Text("참고 값")])'
                    '\ngroup = Card([detail])\ndetail = Card([Text("이전 설명")])'),
        "blocks": [
            {"id": name, "declaration": name, "title": title, "pinned": False,
             "layout": {"x": 0, "y": index, "w": 24, "h": 10}, **({"parentId": "group"} if name == "detail" else {})}
            for index, (name, title) in enumerate((
                ("reference", "참고 제목"), ("group", "비교 그룹"), ("detail", "중첩 설명"),
            ))
        ],
        "conversation": [],
    }
    proposal = 'detail = Card([Text("새 설명")])'
    update_patch = {"type": "patch", "program": proposal, "selectedIds": ["detail"]}
    update = {"kind": "update", "blockIds": ["detail"], "instruction": "중첩 설명을 수정해 주세요."}
    move = {"kind": "move", "blockId": "detail", "targetId": "reference", "position": "after"}
    delete = {"kind": "delete", "blockIds": ["group" if not reject else "missing"]}
    updated = {**document, "program": document["program"].replace(document["program"].splitlines()[-1], proposal)}
    moved = {
        **updated,
        "program": updated["program"].replace("[reference, group]", "[reference, detail, group]").replace(
            "group = Card([detail])", 'group = Card([Text("빈 그룹")])',
        ),
        "blocks": [{k: v for k, v in block.items() if k != "parentId"} for block in updated["blocks"]],
    }
    finished = {
        **moved,
        "program": moved["program"].replace(", group]", "]").replace('group = Card([Text("빈 그룹")])\n', ""),
        "blocks": [block for block in moved["blocks"] if block["id"] != "group"],
    }
    validated = []

    class Model:
        def with_structured_output(self, schema, **kwargs):
            assert schema is GeneratedUI

            async def invoke(messages):
                context = json.loads(messages[-1].content)
                assert context["targetDeclarations"] == ["detail"]
                assert [reference["title"] for reference in context["references"]] == ["참고 제목"]
                assert "참고 값" in context["program"]
                return {"program": proposal}

            return SimpleNamespace(ainvoke=invoke)

    async def check(program):
        assert proposal in program
        return []

    async def stage(source, edits, target_ids):
        validated.append(target_ids)
        if source == document:
            assert edits == [{"kind": "update", "patches": [update_patch]}]
            return updated
        if source == updated:
            assert edits == [move]
            return moved
        assert source == moved and edits == [delete]
        return finished

    async def commit(source, patches, selected_ids, turn):
        assert source == (document if reject else finished)
        assert patches == []
        assert selected_ids == ["reference"]
        assert turn["selectedBlocks"] == [{"id": "reference", "title": "참고 제목"}]
        return {**source, "conversation": [turn]}

    async def orchestrate(*args, canvas, stage_canvas_edit, **kwargs):
        assert canvas["selectedIds"] == ["reference"]
        assert [reference["blockId"] for reference in canvas["references"]] == ["reference"]
        result = await stage_canvas_edit([update, move, delete], {})
        assert result["status"] == ("rejected" if reject else "staged")
        return ResearchResult("편집했습니다.", {})

    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    monkeypatch.setattr(commit_node, "commit_draft_turn", commit)
    graph = workflow.build_research_canvas_agent(
        model=Model(), validator=check, canvas_agent=orchestrate,
    ).builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "reference-is-context"}}
    await graph.aupdate_state(
        config, {"canvasDocument": document, "canvasRevision": 1},
        as_node=RESEARCH_CANVAS_COMMIT_NODE,
    )
    output = await graph.ainvoke({
        "question": "참고 카드를 보면서 중첩 설명을 바꾸고 이동한 다음 비교 그룹을 지워 주세요.",
        "selectedIds": ["reference"], "contextMode": "auto", "expectedRevision": 1, "turnId": "reference-turn",
    }, config)
    assert validated == ([["detail"], ["detail"]] if reject else [["detail"], ["detail"], ["group"]])
    assert output["canvasDocument"]["program"] == (document if reject else finished)["program"]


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

    monkeypatch.setattr(execute_node, "capture_reasoning_summaries", capture)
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
        conversation = project_conversation(saved)
        assert saved["canvasRevision"] == 2
        assert conversation[0] == {
            "id": "previous", "question": "이전 질문", "answer": "이전 답변",
            "activities": [summary_event("legacy-reasoning-summary", "이전 추론 요약")],
        }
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


@pytest.mark.asyncio
@pytest.mark.parametrize("repairable", [True, False])
async def test_connected_create_plans_only_its_operation_after_an_update(monkeypatch, repairable):
    question = "참고 카드의 코드를 비교 카드에 쓰고, 비교 카드 안에 새 근거 카드를 추가해 주세요."
    create_instruction = "비교 카드에 넣을 새 근거 카드를 작성해 주세요."
    document = {
        "id": "draft", "title": "비교", "ticker": "", "conversation": [],
        "program": (
            'root = Col([reference, comparison])\nreference = Card([Text("검토 코드: 오렌지 42")])'
            '\ncomparison = Card([Text("이전 문구")])'
        ),
        "blocks": [
            {"id": name, "title": title, "declaration": name, "pinned": False,
             "layout": {"x": 0, "y": index, "w": 24, "h": 10}}
            for index, (name, title) in enumerate((("reference", "참고 카드"), ("comparison", "비교 카드")))
        ],
    }
    edited = 'comparison = Card([Text("오렌지 42")])'
    updated = {**document, "program": document["program"].replace(document["program"].splitlines()[-1], edited)}
    calls = []
    stages = []

    class Model:
        def with_structured_output(self, schema, **kwargs):
            async def invoke(messages):
                payload = json.loads(messages[1].content)
                assert payload["turnContext"] == question
                assert "오렌지 42" in payload["references"][0]["program"]
                if schema is GeneratedUI:
                    assert payload["targetDeclarations"] == ["comparison"]
                    return {"program": edited}
                assert payload["question"] == create_instruction
                assert "create new panels for the canvas destination" in messages[0].content
                calls.append(payload)
                if len(calls) == 1:
                    # A planner may initially mistake the wider request for another update.
                    return {"edit_selected": True, "edit_ids": ["comparison"]}
                assert "at least one new panel" in messages[-1].content
                return {"panels": [{"type": "visual", "title": "새 근거 카드"}]} if repairable else {}

            return SimpleNamespace(ainvoke=invoke)

    async def check(_program):
        return []

    async def visual(name, panel, instruction, _query, _data_name, _lines, evidence, **kwargs):
        assert instruction == create_instruction
        assert "오렌지 42" in evidence["references"][0]["program"]
        assert panel.title == "새 근거 카드"
        return [f'{name}_content = Text("검토 코드: 오렌지 42")']

    async def stage(source, edits, target_ids):
        stages.append(edits[0]["kind"])
        if edits[0]["kind"] == "update":
            assert source == document and target_ids == ["comparison"]
            assert edits[0]["patches"][0]["program"] == edited
            return updated
        assert source == updated and target_ids == []
        assert edits[0]["placement"] == {"targetId": "comparison", "position": "inside"}
        assert "새 근거 카드" in edits[0]["patches"][0]["program"]
        return {**updated, "blocks": [*updated["blocks"], {"id": "new", "parentId": "comparison"}]}

    async def orchestrate(*args, stage_canvas_edit, **kwargs):
        result = await stage_canvas_edit([
            {"kind": "update", "blockIds": ["comparison"], "instruction": "비교 카드에 검토 코드를 쓰세요."},
            {"kind": "create", "instruction": create_instruction,
             "placement": {"anchorId": "comparison", "position": "inside"}},
        ], {})
        assert result["status"] == ("staged" if repairable else "rejected")
        return ResearchResult("편집했습니다.", {})

    monkeypatch.setattr(turn_execution, "_visual_program", visual)
    monkeypatch.setattr(turn_execution, "stage_draft_edits", stage)
    _, run_connected_canvas = turn_execution.build_turn_execution(
        model=Model(), validator=check, canvas_agent=orchestrate,
    )
    state = {"question": question, "selectedIds": ["reference"], "contextMode": "auto"}
    request = turn_execution._draft_request(state, document)
    _, result = await run_connected_canvas(state, request, document, lambda _: None)
    assert len(calls) == 2
    assert stages == (["update", "create"] if repairable else ["update"])
    if repairable:
        assert result["blocks"][-1] == {"id": "new", "parentId": "comparison"}
    else:
        assert result == document
