"""Execute a Research Canvas turn and stage its result for commit."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable

from deepagents.middleware.skills import SkillsState
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.config import get_stream_writer
from langgraph.graph import END
from langgraph.runtime import Runtime
from langgraph.types import Command

from domains.research_canvas.skill_catalog import (
    pin_prepared_skills,
    prepare_pinned_skills,
)
from infrastructure.llm.reasoning_summary import capture_reasoning_summaries

from ..schemas import CanvasBlockLimitError, Request
from ..state import PendingCanvasTurn, ResearchCanvasState
from ..tools.editing.layout_operations import LayoutRequest, requested_canvas_operation
from ..tools.research.verified_observations import verified_observation_request
from .agent_runtime import selected_agent_runtime
from .deep_research import PreparedResearch, ResearchResult, research_brief
from .diagnostics import log_failure
from .openui.edit_validation import edit_deadline
from .research_loop import apply_skills, call_model, run_tools, validate_todos
from .skill_selection import active_skill_ids
from .turn_execution import _draft_request, _turn_result

SKILL_METADATA_NODE = "SkillsMiddleware.before_agent"
SKILL_PIN_NODE = "SkillsMiddleware.before_model"
TODO_VALIDATION_NODE = "TodoListMiddleware.after_model"
FINALIZE_RESEARCH_NODE = "finalize_research"


class CanvasTurnRuntime:
    """Invocation-local state. Only the completed result crosses the save boundary."""

    __slots__ = (
        "activities",
        "activity_positions",
        "document",
        "finish_canvas",
        "pending",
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
        self.pending: PendingCanvasTurn | None = None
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

    def stage(self, update: dict, staged: dict | None, *, connected: bool, layout: LayoutRequest | None = None) -> None:
        self.pending = {
            "update": update, "staged": staged, "connected": connected,
            "layout": layout is not None, "operation": layout.operation if layout else None,
            "question": self.request.question, "selectedIds": self.request.selectedIds or [],
            "activities": self.activities,
        }


def _turn_runtime(state: ResearchCanvasState) -> CanvasTurnRuntime:
    turn = state.get("canvasTurnRuntime")
    if turn is None:
        raise ValueError("중단된 조사 실행은 처음부터 다시 요청해 주세요.")
    return turn


def _load_canvas_skills(state: ResearchCanvasState, *, automatic: bool):
    document = state.get("canvasDocument")
    try:
        request = Request.model_validate(state) if document is None else _draft_request(state, document)
    except ValueError:
        raise ValueError("리서치 캔버스 질문과 선택한 블록 정보를 확인해 주세요.") from None
    if document is not None and len(request.selectedIds or []) > 8:
        raise ValueError("한 번에 최대 8개 블록을 선택할 수 있습니다.")
    ids = active_skill_ids(request) if automatic and document is not None else request.skillIds
    return {"canvasTurnRuntime": CanvasTurnRuntime(
        request, document, get_stream_writer(), prepare_pinned_skills(ids),
    )}


def _stateless_draft(request: Request) -> dict:
    """Use the same Host staging contract for API requests without a saved draft."""
    blocks = {}
    for block in [*(request.blocks or []), *(request.canvas or [])]:
        existing = blocks.get(block.id, {})
        fields = block.model_dump(exclude_none=True, include={
            "id", "title", "program", "parentId", "query", "source", "sourceUrl", "asOf", "analysisAt",
        })
        if declaration := getattr(block, "statement", None):
            fields["declaration"] = declaration
        layout = {"x": 0, "y": len(blocks), "w": 24, "h": 10}
        for key in layout:
            if (value := getattr(block, key, None)) is not None:
                layout[key] = value
        blocks[block.id] = {**existing, **fields, "layout": layout, "pinned": False}
    return {
        "id": "stateless", "title": "리서치 캔버스", "conversation": [],
        "blocks": list(blocks.values()), "state": request.state or {},
        **({"ticker": request.ticker} if request.ticker else {}),
        **({"program": request.program} if request.program else {}),
    }


def _execution_error(turn_id, error):
    if isinstance(error, CanvasBlockLimitError):
        log_failure("run_failed", stage="execute_graph", reason="block_limit", turn_id=turn_id)
        raise error
    log_failure("run_failed", stage="execute_graph", error_type=type(error).__name__, turn_id=turn_id)
    raise ValueError(
        "리서치 캔버스 작업을 마치지 못했습니다. 질문과 조회 조건을 확인하고 다시 시도해 주세요."
    ) from None


def build_turn_nodes(*, canvas_agent, execute, run_connected_canvas):
    def load_skills(state: ResearchCanvasState):
        return _load_canvas_skills(state, automatic=canvas_agent is research_brief)

    async def pin_skills(state: ResearchCanvasState):
        turn = state.get("canvasTurnRuntime") or load_skills(state)["canvasTurnRuntime"]
        turn.skill_messages = await pin_prepared_skills(turn.skill_state)
        return {"canvasTurnRuntime": turn}

    async def current_turn(state: ResearchCanvasState) -> CanvasTurnRuntime:
        return state.get("canvasTurnRuntime") or (await pin_skills(state))["canvasTurnRuntime"]

    def pilot_selected(turn: CanvasTurnRuntime) -> bool:
        return "sec-filing-pilot" in (turn.skill_state.get("pinned_skills") or [])

    def layout_request(turn: CanvasTurnRuntime):
        request = turn.request
        if turn.document is None or turn.skill_messages or request.contextMode == "answer" or request.quote:
            return None
        if canvas_agent is not None and request.program:
            return None
        return requested_canvas_operation(request.question, request.selectedIds or [], turn.document["blocks"])

    async def start_research(state: ResearchCanvasState):
        turn = await current_turn(state)
        request = turn.request
        pilot = canvas_agent is research_brief and pilot_selected(turn)
        answer_only = request.contextMode == "answer" or (request.quote is not None and request.contextMode != "auto")
        use_response_renderer = turn.document is None or canvas_agent is None or (answer_only and not pilot)
        try:
            layout = None if pilot else layout_request(turn)
            if layout:
                turn.stage(_turn_result([], layout.answer), turn.draft_for_editing(), connected=False, layout=layout)
                return Command(update={"canvasTurnRuntime": turn}, goto=FINALIZE_RESEARCH_NODE)
            # Automatic macro guidance must not bypass the verified multi-series renderer.
            if (canvas_agent is research_brief and not pilot and not answer_only
                    and not (request.program or request.canvas or request.blocks or request.reference_ids
                             or request.quote or request.history)
                    and set(request.skillIds or []) <= {"macro-data", "market-data"}
                    and verified_observation_request(request.question) in {
                        "policy_rate", "global_liquidity", "cost_pass_through", "inflation", "liquidity", "positioning",
                        "inflation_expectations", "drawdowns", "wti", "vix", "fred_single",
                    }):
                update = await execute(request, turn.write)
                turn.stage(update, turn.draft_for_editing(), connected=False)
                return Command(update={"canvasTurnRuntime": turn}, goto=FINALIZE_RESEARCH_NODE)
            runtime = selected_agent_runtime() if canvas_agent is research_brief else None
            if runtime:
                draft = turn.draft_for_editing() or _stateless_draft(request)
                update, staged = await run_connected_canvas(
                    state, request, draft, turn.write, skill_messages=turn.skill_messages,
                    sec_pilot=pilot, agent_runtime=runtime,
                )
                turn.stage(update, staged, connected=True)
                return Command(update={"canvasTurnRuntime": turn}, goto=FINALIZE_RESEARCH_NODE)
            if use_response_renderer:
                return Command(update={"canvasTurnRuntime": turn}, goto="model")
            with capture_reasoning_summaries(turn.publish_reasoning_summary):
                if canvas_agent is not research_brief:
                    update, staged = await run_connected_canvas(
                        state, request, turn.draft_for_editing(), turn.write, skill_messages=turn.skill_messages,
                    )
                    turn.stage(update, staged, connected=True)
                    return Command(update={"canvasTurnRuntime": turn}, goto=FINALIZE_RESEARCH_NODE)
                prepared, complete = await run_connected_canvas(
                    state, request, turn.draft_for_editing(), turn.write,
                    skill_messages=turn.skill_messages, defer=True, sec_pilot=pilot,
                )
                match prepared:
                    case ResearchResult(completed=True):
                        update, staged = await complete(prepared)
                        turn.stage(update, staged, connected=True)
                        return Command(update={"canvasTurnRuntime": turn}, goto=FINALIZE_RESEARCH_NODE)
                    case ResearchResult(brief=message):
                        raise RuntimeError(message)
            turn.research = prepared
            turn.finish_canvas = complete
            prepared.state.update(apply_skills(prepared.state, Runtime(context=prepared.dependencies)))
            goto = "tools" if prepared.pilot is not None else "model"
            return Command(update={"canvasTurnRuntime": turn}, goto=goto)
        except Exception as error:  # noqa: BLE001 - public execution boundary
            _execution_error(state.get("turnId"), error)

    async def canvas_model(state: ResearchCanvasState):
        turn = _turn_runtime(state)
        if turn.research is not None:
            turn = await _research_step(state, call_model)
            route = turn.research.state["route"]
            goto = {"model": "model", "validate_todos": TODO_VALIDATION_NODE, END: FINALIZE_RESEARCH_NODE}[route]
            return Command(update={"canvasTurnRuntime": turn}, goto=goto)

        try:
            # Preserve the direct result and answer-only renderer contracts.
            with capture_reasoning_summaries(turn.publish_reasoning_summary):
                update = await execute(turn.request, turn.write, skill_messages=turn.skill_messages)
            turn.stage(update, turn.draft_for_editing(), connected=False)
            return Command(update={"canvasTurnRuntime": turn}, goto=FINALIZE_RESEARCH_NODE)
        except Exception as error:  # noqa: BLE001 - public execution boundary
            _execution_error(state.get("turnId"), error)

    return load_skills, pin_skills, start_research, canvas_model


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
        partial = research.fail(error)
        guard = research.dependencies.guard
        # Never commit an interrupted edit or a result pending mandatory filing verification.
        if (partial.summary_pending or action is call_model) and guard.validated_edit and not guard.sec_rechecks:
            # A validated batch already exists. No incomplete sibling edit is committed.
            research.state.update(answer=AIMessage(content=partial.brief), route="__end__")
        elif (partial.observations and not guard.sec_rechecks and not guard.edit_attempts
                and action in (run_tools, call_model)):
            research.state.update(answer=AIMessage(content=partial.brief), route="__end__")
        else:
            _execution_error(state.get("turnId"), error)
    except Exception as error:  # noqa: BLE001 - public execution boundary
        _execution_error(state.get("turnId"), error)
    finally:
        edit_deadline.reset(token)
    return turn


async def canvas_validate_todos(state: ResearchCanvasState):
    turn = await _research_step(state, validate_todos, asynchronous=False)
    return {"canvasTurnRuntime": turn}


async def canvas_tools(state: ResearchCanvasState):
    turn = _turn_runtime(state)
    assert turn.research is not None
    pilot = turn.research.pilot
    if pilot is not None:
        async def search_and_write_answer(_state, _runtime):
            return {"answer": await pilot()}

        turn = await _research_step(state, search_and_write_answer)
        return Command(update={"canvasTurnRuntime": turn}, goto=FINALIZE_RESEARCH_NODE)
    turn = await _research_step(state, run_tools)
    assert turn.research is not None
    goto = FINALIZE_RESEARCH_NODE if turn.research.state.get("route") == END else "model"
    return Command(update={"canvasTurnRuntime": turn}, goto=goto)


async def finalize_research(state: ResearchCanvasState):
    turn = _turn_runtime(state)
    try:
        if turn.pending is None:
            assert turn.research is not None and turn.finish_canvas is not None
            update, staged = await turn.finish_canvas(turn.research.finish(turn.research.state["answer"]))
            turn.stage(update, staged, connected=True)
        return {"pendingCanvasTurn": turn.pending, "canvasTurnRuntime": None}
    except Exception as error:  # noqa: BLE001 - public execution boundary
        _execution_error(state.get("turnId"), error)
