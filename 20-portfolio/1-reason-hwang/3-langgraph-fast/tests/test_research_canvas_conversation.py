import json

import pytest
from langchain_core.messages import AIMessage

from graph.primary_graphs.research_canvas_agent.workflow import (
    Request,
    build_research_canvas_agent,
)


class ResearchCanvasModel:
    def __init__(self, plan):
        self.plan = plan
        self.planning = []
        self.answers = []

    def with_structured_output(self, *_args, **_kwargs):
        model = self

        class Planner:
            async def ainvoke(self, messages):
                model.planning.append(json.loads(messages[-1].content))
                return model.plan

        return Planner()

    async def ainvoke(self, messages):
        self.answers.append(json.loads(messages[-1].content))
        return AIMessage(content="왼쪽은 금리 차트입니다.")


def canvas():
    return [
        {
            "id": "left",
            "title": "금리",
            "program": 'root = Col([Text("금리 추이")])',
            "query": {"type": "fred", "series": "FEDFUNDS"},
            "x": 0,
            "y": 0,
            "w": 12,
            "h": 8,
        },
        {
            "id": "right",
            "title": "고용",
            "program": 'root = Col([Text("고용 추이")])',
            "query": {"type": "fred", "series": "UNRATE"},
            "x": 12,
            "y": 0,
            "w": 12,
            "h": 8,
        },
    ]


@pytest.mark.asyncio
async def test_auto_follow_up_reads_left_panel_and_never_changes_canvas():
    model = ResearchCanvasModel({"explain_canvas": True, "context_ids": ["left"]})
    reads = []

    async def reader(query):
        reads.append(query.series)
        return {"rows": [{"date": "2026-10-01", "value": 3.0}], "source": "FRED"}

    graph = build_research_canvas_agent(model=model, reader=reader)
    history = [{"role": "user", "text": "금리와 고용 차트를 보여줘."}]
    events = [
        event
        async for event in graph.astream(
            {
                "question": "왼쪽 차트를 설명해줘",
                "canvas": canvas(),
                "history": history,
            },
            stream_mode="custom",
        )
    ]

    assert [event["type"] for event in events] == ["status", "answer", "done"]
    assert model.planning[0]["canvas"][0]["x"] == 0
    assert "program" not in model.planning[0]["canvas"][0]
    assert reads == ["FEDFUNDS"]
    answer = model.answers[0]
    assert answer["history"] == history
    assert answer["targets"][0]["id"] == "left"
    assert "금리 추이" in answer["targets"][0]["program"]
    assert answer["targets"][0]["observations"]["rows"][0]["value"] == 3.0


@pytest.mark.asyncio
async def test_selected_explanation_skips_planning_and_reports_provider_failure():
    from domains.research_canvas.data import ResearchCanvasDataError

    model = ResearchCanvasModel({})

    async def reader(_query):
        raise ResearchCanvasDataError("응답 실패")

    result = await build_research_canvas_agent(model=model, reader=reader).ainvoke(
        {
            "question": "선택한 차트를 설명해줘.",
            "canvas": canvas(),
            "selectedIds": ["right"],
            "contextMode": "answer",
        }
    )
    assert not model.planning
    assert result["result"]["blocks"] == []
    assert result["canvas"] is None
    assert result["selectedIds"] is None
    assert model.answers[0]["targets"][0]["id"] == "right"
    assert model.answers[0]["targets"][0]["observations"] == {"error": "응답 실패"}


def test_context_scope_rejects_missing_or_duplicate_panel_ids():
    payload = {"question": "선택한 블록", "canvas": canvas()}
    with pytest.raises(ValueError, match="현재 리서치 캔버스"):
        Request.model_validate({**payload, "selectedIds": ["missing"]})
    with pytest.raises(ValueError, match="서로 다른 블록 ID"):
        Request.model_validate({**payload, "selectedIds": ["left", "left"]})


@pytest.mark.asyncio
async def test_selected_edit_can_only_replace_explicit_panel():
    model = ResearchCanvasModel(
        {
            "panels": [
                {"id": "right", "title": "물가", "type": "fred", "series": "CPIAUCSL"}
            ]
        }
    )

    async def reader(query):
        assert query.series == "CPIAUCSL"
        return {"rows": [], "source": "FRED"}

    async def check(program):
        assert 'CanvasItem("right"' in program
        return []

    blocks = canvas()
    selected = {
        key: value
        for key, value in blocks[1].items()
        if key not in {"x", "y", "w", "h"}
    }
    result = await build_research_canvas_agent(
        model=model, reader=reader, validator=check
    ).ainvoke(
        {
            "question": "오른쪽 차트를 물가로 바꿔줘.",
            "canvas": blocks,
            "blocks": [selected],
        }
    )

    assert [block["id"] for block in result["result"]["blocks"]] == ["right"]
    assert not model.answers
    assert model.planning[0]["canvas"][0]["id"] == "left"
