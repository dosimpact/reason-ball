"""Execute a Research Canvas turn and stage its result for commit."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable

from deepagents.middleware.skills import SkillsState
from langchain_core.messages import HumanMessage
from langgraph.config import get_stream_writer
from langgraph.graph import END
from langgraph.runtime import Runtime
from langgraph.types import Command

from domains.research_canvas.skill_catalog import (
    pin_prepared_skills,
    prepare_pinned_skills,
)
from graph.provider.reasoning_summary import capture_reasoning_summaries

from ..diagnostics import log_failure
from ..schemas import CanvasBlockLimitError, Request
from ..state import PendingCanvasTurn, ResearchCanvasState
from ..tools.editing.layout_operations import LayoutRequest, requested_canvas_operation
from ..tools.research.sec_research import is_sec_pilot_turn
from ..tools.research.verified_observations import verified_observation_request
from .deep_research import PreparedResearch, ResearchResult, research_brief
from .openui.edit_validation import edit_deadline
from .openui.panels.sec_fiscal_views import (
    requested_quarterly_net_income,
    requested_quarterly_revenue,
    requested_ttm_per,
)
from .openui.starter_examples import STARTER_EXAMPLES
from .planning import (
    _company_introduction_ticker,
    _market_chart_plan,
    _simple_commodity_request,
)
from .research_loop import apply_skills, call_model, run_tools, validate_todos
from .turn_execution import _STANDARD_WORKBOOKS, _draft_request, _turn_result

SKILL_METADATA_NODE = "SkillsMiddleware.before_agent"
SKILL_PIN_NODE = "SkillsMiddleware.before_model"
TODO_VALIDATION_NODE = "TodoListMiddleware.after_model"
SPECIALIZED_TURN_NODE = "run_specialized_turn"


class CanvasTurnRuntime:
    """Invocation-local state. Only the completed result crosses the save boundary."""

    __slots__ = (
        "activities",
        "activity_positions",
        "document",
        "finish_canvas",
        "request",
        "research",
        "skill_messages",
        "skill_state",
        "stream",
    )

    def __init__(self, request: Request, document: dict | None, stream: Callable[[dict], None], skill_state: SkillsState):
        self.request = request
        self.document = document
        self.stream = stream
        self.skill_state = skill_state
        self.activities: list[dict] = []
        self.activity_positions: dict[tuple[str, str | None], int] = {}
        self.skill_messages: list[HumanMessage] = []
        self.research: PreparedResearch | None = None
        self.finish_canvas: Callable[[ResearchResult], Awaitable[tuple[dict, dict]]] | None = None

    def write(self, event: dict) -> None:
        self.stream(event)
        if self.document is None:
            return
        entry = event
        match event["type"]:
            case "status":
                activity = event.get("activity")
                if activity is None:
                    self.activities.append(event)
                    return
                entry = {"type": "tool", **activity}
                key = ("tool", activity["id"])
            case "reasoning_summary":
                key = ("reasoning_summary", event["id"])
            case "todos":
                key = ("todos", None)
            case _:
                return
        position = self.activity_positions.setdefault(key, len(self.activities))
        if position == len(self.activities):
            self.activities.append(entry)
        else:
            self.activities[position] = entry

    def publish_reasoning_summary(self, activity_id: str, summary: str) -> None:
        self.write({"type": "reasoning_summary", "id": activity_id, "summary": summary})

    def draft_for_editing(self) -> dict | None:
        return {**self.document, "conversation": []} if self.document is not None else None

    def stage(self, update: dict, staged: dict | None, *, connected: bool, layout: LayoutRequest | None = None) -> dict:
        pending: PendingCanvasTurn = {
            "update": update, "staged": staged, "connected": connected,
            "layout": layout is not None, "operation": layout.operation if layout else None,
            "question": self.request.question, "selectedIds": self.request.selectedIds or [],
            "activities": self.activities,
        }
        return {"pendingCanvasTurn": pending, "canvasTurnRuntime": None}


def _turn_runtime(state: ResearchCanvasState) -> CanvasTurnRuntime:
    turn = state.get("canvasTurnRuntime")
    if turn is None:
        raise ValueError("중단된 조사 실행은 처음부터 다시 요청해 주세요.")
    return turn


def _connected_request(turn: CanvasTurnRuntime, canvas_agent) -> bool:
    request = turn.request
    if canvas_agent is None or turn.document is None:
        return False
    if is_sec_pilot_turn(request.question):
        return True
    if request.contextMode == "answer" or request.quote:
        return False
    if turn.skill_messages or request.program:
        return True
    question = request.question
    return not (
        (not request.history and (question.strip() in STARTER_EXAMPLES or question.strip() in _STANDARD_WORKBOOKS))
        or _company_introduction_ticker(question)
        or requested_quarterly_revenue(question, request.ticker)
        or requested_quarterly_net_income(question, request.ticker)
        or requested_ttm_per(question)
        or _market_chart_plan(question, request.ticker)
        or _simple_commodity_request(question)
        or verified_observation_request(question)
    )


def load_canvas_skills(state: ResearchCanvasState):
    document = state.get("canvasDocument")
    try:
        request = Request.model_validate(state) if document is None else _draft_request(state, document)
    except ValueError:
        raise ValueError("리서치 캔버스 질문과 선택한 블록 정보를 확인해 주세요.") from None
    if document is not None and len(request.selectedIds or []) > 8:
        raise ValueError("한 번에 최대 8개 블록을 선택할 수 있습니다.")
    return {"canvasTurnRuntime": CanvasTurnRuntime(
        request, document, get_stream_writer(), prepare_pinned_skills(request.skillIds),
    )}


async def pin_canvas_skills(state: ResearchCanvasState):
    turn = state.get("canvasTurnRuntime") or load_canvas_skills(state)["canvasTurnRuntime"]
    turn.skill_messages = await pin_prepared_skills(turn.skill_state)
    return {"canvasTurnRuntime": turn}


async def _resume_before_research(state: ResearchCanvasState) -> CanvasTurnRuntime:
    return state.get("canvasTurnRuntime") or (await pin_canvas_skills(state))["canvasTurnRuntime"]


def _execution_error(turn_id, error):
    if isinstance(error, CanvasBlockLimitError):
        log_failure("run_failed", stage="execute_graph", reason="block_limit", turn_id=turn_id)
        raise error
    log_failure("run_failed", stage="execute_graph", error_type=type(error).__name__, turn_id=turn_id)
    raise ValueError(
        "리서치 캔버스 작업을 마치지 못했습니다. 질문과 조회 조건을 확인하고 다시 시도해 주세요."
    ) from None


def build_turn_nodes(*, canvas_agent, execute, run_connected_canvas):
    def select_route(state: ResearchCanvasState):
        turn = _turn_runtime(state)
        if canvas_agent is research_brief and _connected_request(turn, canvas_agent) and not is_sec_pilot_turn(turn.request.question):
            return "prepare_research"
        return SPECIALIZED_TURN_NODE

    async def start_research(state: ResearchCanvasState):
        turn = await _resume_before_research(state)
        try:
            with capture_reasoning_summaries(turn.publish_reasoning_summary):
                prepared, complete = await run_connected_canvas(
                    state, turn.request, turn.draft_for_editing(), turn.write,
                    skill_messages=turn.skill_messages, defer=True,
                )
            assert isinstance(prepared, PreparedResearch) and prepared.pilot is None
            turn.research = prepared
            turn.finish_canvas = complete
            prepared.state.update(apply_skills(prepared.state, Runtime(context=prepared.dependencies)))
            return {"canvasTurnRuntime": turn}
        except Exception as error:  # noqa: BLE001 - public execution boundary
            _execution_error(state.get("turnId"), error)

    async def run_specialized_turn(state: ResearchCanvasState):
        turn = await _resume_before_research(state)
        request = turn.request
        try:
            staged = turn.draft_for_editing()
            connected = _connected_request(turn, canvas_agent)
            layout = (
                requested_canvas_operation(request.question, request.selectedIds or [], turn.document["blocks"])
                if not turn.skill_messages and not connected and turn.document is not None
                and request.contextMode != "answer" and not request.quote else None
            )
            with capture_reasoning_summaries(turn.publish_reasoning_summary):
                if connected:
                    update, staged = await run_connected_canvas(
                        state, request, staged, turn.write, skill_messages=turn.skill_messages,
                    )
                else:
                    update = _turn_result([], layout.answer) if layout else await execute(
                        request, turn.write, skill_messages=turn.skill_messages,
                    )
            return turn.stage(update, staged, connected=connected, layout=layout)
        except Exception as error:  # noqa: BLE001 - public execution boundary
            _execution_error(state.get("turnId"), error)

    async def resume_legacy_turn(state: ResearchCanvasState):
        # Checkpoints from before the graph was flattened may already be at commit_turn.
        return await run_specialized_turn(state)

    return start_research, run_specialized_turn, select_route, resume_legacy_turn


async def _research_step(state: ResearchCanvasState, action, *, asynchronous: bool = True):
    turn = _turn_runtime(state)
    research = turn.research
    assert research is not None
    token = edit_deadline.set(research.deadline)
    try:
        with capture_reasoning_summaries(turn.publish_reasoning_summary):
            async with asyncio.timeout(max(0, research.deadline - time.monotonic())):
                runtime = Runtime(context=research.dependencies)
                if asynchronous:
                    updates = await action(research.state, runtime)
                else:
                    updates = action(research.state, runtime)
                research.state.update(updates)
    except TimeoutError as error:
        research.fail(error)
        _execution_error(state.get("turnId"), error)
    except Exception as error:  # noqa: BLE001 - public execution boundary
        _execution_error(state.get("turnId"), error)
    finally:
        edit_deadline.reset(token)
    return turn


async def canvas_model(state: ResearchCanvasState):
    turn = await _research_step(state, call_model)
    route = turn.research.state["route"]
    goto = {"model": "model", "validate_todos": TODO_VALIDATION_NODE, END: "finalize_research"}[route]
    return Command(update={"canvasTurnRuntime": turn}, goto=goto)


async def canvas_validate_todos(state: ResearchCanvasState):
    turn = await _research_step(state, validate_todos, asynchronous=False)
    return {"canvasTurnRuntime": turn}


async def canvas_tools(state: ResearchCanvasState):
    turn = await _research_step(state, run_tools)
    return {"canvasTurnRuntime": turn}


async def finalize_research(state: ResearchCanvasState):
    turn = _turn_runtime(state)
    assert turn.research is not None and turn.finish_canvas is not None
    try:
        update, staged = await turn.finish_canvas(turn.research.finish(turn.research.state["answer"]))
        return turn.stage(update, staged, connected=True)
    except Exception as error:  # noqa: BLE001 - public execution boundary
        _execution_error(state.get("turnId"), error)
