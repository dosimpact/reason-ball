"""Deterministic model and connector for the Bruno tool-loop regression suite."""

import asyncio
import json
from types import SimpleNamespace

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from graph.primary_graphs.research_canvas_agent import workflow
from graph.primary_graphs.research_canvas_agent.node.deep_research import (
    research_brief,
)
from graph.primary_graphs.research_canvas_agent.schemas import FredQuery, PanelPlan
from server.server import app

TITLE = "미국 10년물 금리 표"


def tool_response(name, arguments, call_id):
    return AIMessage(content="", tool_calls=[{"name": name, "args": arguments, "id": call_id}])


class FixtureModel(FakeMessagesListChatModel):
    def bind_tools(self, tools, **kwargs):
        return self

    def with_structured_output(self, schema, **kwargs):
        async def choose(messages):
            if schema.__name__ == "GeneratedUI":
                details = json.loads(messages[-1].content)
                declaration, = details["targetDeclarations"]
                return schema(program=f'{declaration} = Card([Title("수정된 참고 카드"),Text("새 설명")])')
            return schema(panels=[PanelPlan(
                type="observation", title=TITLE, observation_id="observation_1",
                plot="table", category="date", value_fields=["value"]
            )])
        return SimpleNamespace(ainvoke=choose)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        data = next(json.loads(msg.content) for msg in messages
                    if isinstance(msg, HumanMessage) and isinstance(msg.content, str) and '"question"' in msg.content)
        task = data["question"]
        if task.startswith("스킬 연결 검증"):
            pinned = [
                message for message in messages
                if message.additional_kwargs.get("lc_source") == "pinned_skill"
            ]
            names = [
                message.additional_kwargs["skill"]["name"] for message in pinned
                if "directly verified observations" in message.text or "comparability limitations" in message.text
            ]
            return ChatResult(generations=[ChatGeneration(
                message=AIMessage(content=f"적용 스킬: {', '.join(names) or '없음'}"),
            )])
        canvas = data["canvas"]
        selected = canvas["selectedIds"]
        tools = [message for message in messages if isinstance(message, ToolMessage)]
        todo_count = sum(item.name == "write_todos" for item in tools)
        already_read = any(item.name == "read_fred_series" for item in tools)
        attempted_edit = next((item for item in tools if item.name == "edit_canvas"), None)
        lookup_only = "값만" in task or "조회만" in task
        creates = "표로" in task or "표를 만들어" in task
        if creates and not todo_count:
            todo = [
                {"content": "FRED에서 미국 10년 국채금리를 조회", "status": "in_progress"},
                {"content": "관측값과 출처가 담긴 표를 캔버스에 추가", "status": "pending"},
            ]
            result = tool_response("write_todos", {"todos": todo}, "qa-plan")
        elif (creates or lookup_only) and not already_read:
            result = tool_response("read_fred_series", {"series": "DGS10"}, "qa-fred")
        elif creates and not attempted_edit:
            create = {"kind": "create", "instruction": "조회 근거를 관측일과 금리 표로 표시", "observationIds": ["observation_1"]}
            if selected and "대체" in task:
                create["placement"] = {"anchorId": selected[0], "position": "before"}
                target = "missing-block" if "실패" in task else selected[0]
                operations = [create, {"kind": "delete", "blockIds": [target]}]
            else:
                operations = [create]
            result = tool_response("edit_canvas", {"operations": operations}, "qa-edit")
        elif not (creates or lookup_only) and not attempted_edit and selected:
            if "삭제" in task:
                edit = {"kind": "delete", "blockIds": selected}
            elif "제목" in task:
                edit = {"kind": "update", "blockIds": selected, "instruction": "제목과 본문 바꾸기"}
            else:
                direction = "up" if "위로" in task else "down"
                edit = {"kind": "move", "blockId": selected[0], "direction": direction}
            result = tool_response("edit_canvas", {"operations": [edit]}, "qa-edit")
        elif creates and todo_count == 1:
            applied = json.loads(attempted_edit.content).get("status") == "staged"
            todo = [
                {"content": "FRED에서 미국 10년 국채금리를 조회", "status": "completed"},
                {"content": "관측값과 출처가 담긴 표를 캔버스에 추가", "status": "completed" if applied else "pending"},
            ]
            result = tool_response("write_todos", {"todos": todo}, "qa-finish")
        elif lookup_only:
            result = AIMessage(content="미국 10년 국채금리는 2026-11-27 기준 4.20%입니다. 출처는 FRED입니다.")
        else:
            result = AIMessage(content="요청한 작업을 처리했습니다.")
        return ChatResult(generations=[ChatGeneration(message=result)])


async def lookup(query):
    await asyncio.sleep(1.2)
    assert isinstance(query, FredQuery) and query.series == "DGS10"
    return {
        "source": "FRED", "sourceUrl": "https://fred.stlouisfed.org/series/DGS10",
        "asOf": "2026-11-27", "unit": "%", "status": "ready",
        "rows": [{"date": "2026-11-25", "value": 4.18}, {"date": "2026-11-27", "value": 4.20}],
    }

workflow.research_canvas_agent = workflow.build_research_canvas_agent(
    model=FixtureModel(responses=[]), reader=lookup, canvas_agent=research_brief,
)

__all__ = ["app"]
