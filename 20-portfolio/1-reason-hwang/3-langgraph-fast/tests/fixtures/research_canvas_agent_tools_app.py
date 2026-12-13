"""Deterministic model and connector for the Bruno tool-loop regression suite."""

import asyncio
import json
from types import SimpleNamespace

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from graph.agents.research_canvas_agent import workflow
from graph.agents.research_canvas_agent.nodes.deep_research import (
    research_brief,
)
from graph.agents.research_canvas_agent.schemas import (
    FredQuery,
    PanelPlan,
    SecQuery,
)
from server.server import app

TITLE = "미국 10년물 금리 표"
QUARTERLY_TITLE = "AAPL 분기 매출 (USD)"
QUARTERLY_SOURCE = "https://www.sec.gov/Archives/edgar/data/320193/000032019325000057/0000320193-25-000057-index.htm"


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
            details = json.loads(messages[-1].content)
            if "AAPL 분기 매출" in details.get("question", ""):
                return schema(panels=[
                    PanelPlan(
                        type="observation", title=QUARTERLY_TITLE, observation_id="observation_1",
                        plot="table", category="periodEnd", value_fields=["fiscalQuarter", "value", "unit"],
                    ),
                    PanelPlan(
                        type="observation", title="AAPL 매출 추이", observation_id="observation_1",
                        plot="bar", category="periodEnd", value_fields=["value"],
                    ),
                ])
            return schema(panels=[PanelPlan(
                type="observation", title=TITLE, observation_id="observation_1",
                plot="table", category="date", value_fields=["value"]
            )])
        return SimpleNamespace(ainvoke=choose)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        data = next(json.loads(msg.content) for msg in messages
                    if isinstance(msg, HumanMessage) and isinstance(msg.content, str) and '"question"' in msg.content)
        task = data["question"]
        if "AAPL 분기 매출" in task:
            result = self._quarterly_response(messages)
            return ChatResult(generations=[ChatGeneration(message=result)])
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

    def _quarterly_response(self, messages):
        pinned = [
            message.additional_kwargs["skill"]["name"] for message in messages
            if message.additional_kwargs.get("lc_source") == "pinned_skill"
        ]
        if "quarterly-financials" not in pinned:
            return AIMessage(content="분기 실적 스킬을 확인하지 못했습니다.")
        tools = {item.name: item for item in messages if isinstance(item, ToolMessage)}
        if "read_company_filings" not in tools:
            return tool_response(
                "read_company_filings", {"ticker": "AAPL", "revenue_quarters": 8}, "qa-filings",
            )
        if "edit_canvas" not in tools:
            read_result = json.loads(tools["read_company_filings"].content)
            operation = {
                "kind": "create", "instruction": "AAPL 분기 매출을 표와 차트로 표시",
                "observationIds": [read_result["observationId"]],
            }
            return tool_response("edit_canvas", {"operations": [operation]}, "qa-quarterly-edit")
        return AIMessage(content="SEC 공시의 AAPL 분기 매출입니다. 적용 스킬: " + ", ".join(sorted(pinned)))


async def lookup(query):
    if isinstance(query, SecQuery):
        assert query.ticker == "AAPL"
        return {
            "source": "SEC EDGAR", "sourceUrl": QUARTERLY_SOURCE,
            "currency": "USD",
            "annualFinancials": [{
                "periodEnd": "2024-09-28", "revenue": 391035000000, "filingUrl": QUARTERLY_SOURCE,
            }],
            "rows": [
                {"metric": "revenue", "periodStart": start, "periodEnd": end, "filed": filed,
                 "fiscalQuarter": quarter, "fiscalYear": 2025, "form": "10-Q", "value": value,
                 "unit": "USD", "filingUrl": QUARTERLY_SOURCE}
                for start, end, filed, quarter, value in [
                    ("2024-09-29", "2024-12-28", "2025-01-31", "Q1", 124300000000),
                    ("2024-12-29", "2025-03-29", "2025-05-02", "Q2", 95359000000),
                ]
            ] + [{
                "metric": "netIncome", "periodStart": "2024-12-29", "periodEnd": "2025-03-29",
                "filed": "2025-05-02", "fiscalQuarter": "Q2", "fiscalYear": 2025,
                "form": "10-Q", "value": 24780000000, "unit": "USD", "filingUrl": QUARTERLY_SOURCE,
            }],
        }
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
