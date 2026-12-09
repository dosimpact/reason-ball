import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from graph.primary_graphs.research_canvas_agent.node.openui.program import statements
from graph.primary_graphs.research_canvas_agent.node.openui.starter_examples import (
    STARTER_DEFINITIONS,
)
from graph.primary_graphs.research_canvas_agent.workflow import (
    build_research_canvas_agent,
)


def test_example_questions_match_host_group():
    app = Path(__file__).resolve().parents[2]
    groups = (app / "1-fe-host/src/_pages/research-canvas/model/starter-groups.ts").read_text(encoding="utf-8")
    example_group = groups.split('id: "canvas-examples"', 1)[1]
    host_questions = re.search(r"questions: \[(.*?)\]", example_group, re.DOTALL)
    assert host_questions is not None
    assert re.findall(r'"([^"]+)"', host_questions[1]) == [question for question, _ in STARTER_DEFINITIONS.values()]


@pytest.mark.asyncio
@pytest.mark.parametrize(("question", "example"), STARTER_DEFINITIONS.values())
async def test_prepares_example_without_model_or_prefetch(question, example, monkeypatch):
    def unavailable(*_args):
        pytest.fail("The example should use existing browser queries or labelled sample data.")

    monkeypatch.setattr("graph.primary_graphs.research_canvas_agent.node.turn_execution.ModelSettings.from_env", unavailable)

    checked = []

    async def validator(program):
        checked.append(program)
        return []

    graph = build_research_canvas_agent(validator=validator, reader=unavailable, researcher=unavailable)
    events = [event async for event in graph.astream({"question": question, "contextMode": "auto"}, stream_mode="custom")]

    patches = [event for event in events if event["type"] == "patch"]
    assert [patch["blocks"][0]["title"] for patch in patches] == [panel.title for panel in example.panels]
    assert len(checked) == len(patches) + bool(example.inline_program)
    assert {panel.name for panel in example.panels}.issubset(statements(checked[-1]))
    answer = next(event for event in events if event["type"] == "answer")
    assert answer.get("program") == example.inline_program
    if example.inline_program:
        assert statements(answer["program"])["inlineComparison"].startswith("inlineComparison = Card(")
    assert all("CanvasItem(" not in program for program in checked)
    assert events[-1] == {"type": "done"}


@pytest.mark.asyncio
@pytest.mark.parametrize("question,existing_canvas", [
    (STARTER_DEFINITIONS["sample-financials"][0] + " 가람의 성장률도 설명해 줘.", False),
    (STARTER_DEFINITIONS["sample-financials"][0], True),
])
async def test_research_path_handles_free_questions_and_existing_canvases(question, existing_canvas):
    planned = []

    class Planner:
        def with_structured_output(self, _schema, **_kwargs):
            return SimpleNamespace(ainvoke=self.plan)

        async def plan(self, messages):
            planned.append(messages)
            return {"answer": "일반 연구 경로"}

        async def ainvoke(self, _messages):
            return AIMessage(content="일반 연구 경로")

    async def researcher(*_args):
        return SimpleNamespace(brief="", observations={})

    payload = {"question": question}
    if existing_canvas:
        payload["program"] = 'root = Col([panel])\npanel = Text("기존 연구")'
    output = await build_research_canvas_agent(model=Planner(), researcher=researcher).ainvoke(payload)

    assert len(planned) == 1
    assert output["result"]["patches"] == []
