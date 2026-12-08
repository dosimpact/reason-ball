import pytest
from langgraph.checkpoint.memory import InMemorySaver

from graph.identifiers import RESEARCH_CANVAS_COMMIT_NODE
from graph.primary_graphs.research_canvas_agent.conversation import project_conversation
from graph.primary_graphs.research_canvas_agent.tools.editing.layout_operations import (
    requested_canvas_operation,
)
from graph.primary_graphs.research_canvas_agent.workflow import (
    build_research_canvas_agent,
)

BLOCKS = [
    {"id": "sales", "title": "분기 매출"},
    {"id": "group", "title": "업종 비교"},
    {"id": "metrics", "title": "Market Metrics"},
]


@pytest.mark.parametrize(
    ("question", "selected", "expected"),
    [
        ("한 칸 위로 옮겨줘", ["sales"], {"kind": "move", "blockId": "sales", "direction": "up"}),
        ("선택한 블록을 한 칸 아래로 이동해 줘!", ["sales"],
         {"kind": "move", "blockId": "sales", "direction": "down"}),
        ("선택한 블록 삭제해줘", ["sales", "metrics"],
         {"kind": "delete", "blockIds": ["sales", "metrics"]}),
        ("선택한 블록을 ‘업종 비교’ 앞으로 옮겨줘", ["sales"],
         {"kind": "move", "blockId": "sales", "targetId": "group", "position": "before"}),
        ("‘업종 비교’ 블록 뒤에 옮겨주세요", ["sales"],
         {"kind": "move", "blockId": "sales", "targetId": "group", "position": "after"}),
        ('Move the selected block inside "market metrics"', ["sales"],
         {"kind": "move", "blockId": "sales", "targetId": "metrics", "position": "inside"}),
    ],
)
def test_explicit_commands_resolve_selected_sources_and_named_destinations(question, selected, expected):
    result = requested_canvas_operation(question, selected, BLOCKS)
    assert result is not None
    assert result.operation == expected


@pytest.mark.parametrize(
    "question",
    [
        "이 블록을 어떻게 한 칸 위로 옮겨?",
        "선택한 블록 삭제해줘?",
        "선택한 블록을 삭제해야 할까",
        "“선택한 블록 삭제해줘”라고 하려면 어떻게 해야 해요",
        "선택한 블록의 설명을 한 줄로 줄여줘",
    ],
)
def test_questions_and_content_edits_are_not_layout_commands(question):
    assert requested_canvas_operation(question, ["sales"], BLOCKS) is None


@pytest.mark.parametrize(
    ("question", "selected", "blocks", "message"),
    [
        ("선택한 블록 삭제해줘", [], BLOCKS, "선택해 주세요"),
        ("한 칸 위로 옮겨줘", ["sales", "group"], BLOCKS, "하나만 선택"),
        ("선택한 블록을 찾을 수 없는 제목 앞으로 옮겨줘", ["sales"], BLOCKS, "정확한 제목"),
        ("업종 비교 안으로 옮겨줘", ["sales"], [*BLOCKS, {"id": "other", "title": "업종 비교"}],
         "정확한 제목"),
    ],
)
def test_ambiguous_targets_leave_the_canvas_alone(question, selected, blocks, message):
    result = requested_canvas_operation(question, selected, blocks)
    assert result is not None
    assert result.operation is None
    assert message in result.answer


@pytest.mark.asyncio
@pytest.mark.parametrize("validator_rejects", [False, True])
async def test_managed_operation_uses_one_authoritative_checkpoint(monkeypatch, validator_rejects):
    graph = build_research_canvas_agent(model=object()).builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "layout-operation-test"}}
    document = {
        "id": "draft",
        "title": "Layout test",
        "ticker": "",
        "blocks": [
            {**block, "declaration": block["id"], "layout": {"x": 0, "y": index, "w": 24, "h": 10}}
            for index, block in enumerate(BLOCKS[:2])
        ],
        "program": 'root = Col([sales, group])\nsales = Card([Text("sales")])\ngroup = Card([Text("group")])',
        "conversation": [],
    }
    await graph.aupdate_state(
        config, {"canvasDocument": document, "canvasRevision": 2},
        as_node=RESEARCH_CANVAS_COMMIT_NODE,
    )
    calls = []

    async def commit(source, patches, selected_ids, turn, *, operation):
        assert source == document
        assert patches == []
        assert selected_ids == ["group"]
        assert operation == {"kind": "move", "blockId": "group", "direction": "up"}
        calls.append(operation)
        if validator_rejects:
            raise ValueError("Host rejected the draft")
        return {
            **source,
            "blocks": list(reversed(source["blocks"])),
            "program": source["program"].replace("[sales, group]", "[group, sales]"),
            "conversation": [{**turn, "answer": "선택한 블록을 옮겼습니다."}],
        }

    monkeypatch.setattr("graph.primary_graphs.research_canvas_agent.node.commit_turn.commit_draft_turn", commit)
    payload = {
        "question": "한 칸 위로 옮겨줘",
        "contextMode": "auto",
        "selectedIds": ["group"],
        "turnId": "move",
        "expectedRevision": 2,
        "program": 'root = Text("untrusted client program")',
    }
    with pytest.raises(ValueError, match="최신 작업본"):
        await graph.ainvoke({**payload, "expectedRevision": 1}, config)
    assert calls == []

    events = []

    async def invoke():
        async for event in graph.astream(payload, config, stream_mode="custom"):
            events.append(event)

    if validator_rejects:
        with pytest.raises(ValueError, match="작업을 마치지 못했습니다"):
            await invoke()
    else:
        await invoke()
    assert len(calls) == 1
    checkpoint = (await graph.aget_state(config)).values
    if validator_rejects:
        assert events == []
        assert checkpoint["canvasDocument"] == document
        assert checkpoint["canvasRevision"] == 2
    else:
        assert [event["type"] for event in events] == ["answer", "done"]
        assert checkpoint["canvasRevision"] == 3
        assert project_conversation(checkpoint)[0]["answer"] == events[0]["message"]
        assert [block["id"] for block in checkpoint["canvasDocument"]["blocks"]] == ["group", "sales"]
