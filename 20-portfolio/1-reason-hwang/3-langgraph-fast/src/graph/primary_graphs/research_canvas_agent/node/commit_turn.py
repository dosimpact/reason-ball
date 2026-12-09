"""Execute and commit a Research Canvas turn with its activity events."""

from __future__ import annotations

from langgraph.config import get_stream_writer

from domains.research_canvas.skill_catalog import pin_skills
from graph.provider.reasoning_summary import capture_reasoning_summaries

from ..conversation import (
    conversation_channels,
    managed_result_receiver,
    project_conversation,
)
from ..diagnostics import log_failure
from ..draft_document import commit_draft_turn
from ..schemas import CanvasBlockLimitError, Request
from ..state import ResearchCanvasState
from ..tools.editing.layout_operations import requested_canvas_operation
from ..tools.research.sec_research import is_sec_pilot_turn
from ..tools.research.verified_observations import verified_observation_request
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
from .turn_execution import _STANDARD_WORKBOOKS, _draft_request, _turn_result


def build_commit_turn(*, canvas_agent, execute, run_connected_canvas):
    async def commit_turn(state: ResearchCanvasState):
        document = state.get("canvasDocument")
        revision = state.get("canvasRevision")
        turn_id = state.get("turnId")
        try:
            request = Request.model_validate(state) if document is None else _draft_request(state, document)
        except ValueError:
            raise ValueError(
                "리서치 캔버스 질문과 선택한 블록 정보를 확인해 주세요."
            ) from None
        if document is not None and len(request.selectedIds or []) > 8:
            raise ValueError("한 번에 최대 8개 블록을 선택할 수 있습니다.")
        skill_messages = await pin_skills(request.skillIds)
        stream = get_stream_writer()
        activities = []
        activity_positions = {}

        def writer(event: dict) -> None:
            stream(event)
            if document is None:
                return
            entry = event
            match event["type"]:
                case "status":
                    activity = event.get("activity")
                    if activity is None:
                        activities.append(event)
                        return
                    entry = {"type": "tool", **activity}
                    key = ("tool", activity["id"])
                case "reasoning_summary":
                    key = ("reasoning_summary", event["id"])
                case "todos":
                    key = ("todos", None)
                case _:
                    return
            position = activity_positions.setdefault(key, len(activities))
            if position == len(activities):
                activities.append(entry)
            else:
                activities[position] = entry

        def publish_reasoning_summary(activity_id: str, summary: str) -> None:
            writer({"type": "reasoning_summary", "id": activity_id, "summary": summary})

        stage = "execute_graph"
        try:
            selected_ids = request.selectedIds or []
            # The Host validator still accepts the original wire format.
            staged = {**document, "conversation": []} if document is not None else None
            pilot = is_sec_pilot_turn(request.question)
            connected = canvas_agent is not None and document is not None and (pilot or (
                request.contextMode != "answer" and not request.quote
                and (skill_messages or not (
                    not request.program and (
                        (not request.history and (
                            request.question.strip() in STARTER_EXAMPLES or request.question.strip() in _STANDARD_WORKBOOKS
                        ))
                        or _company_introduction_ticker(request.question)
                        or requested_quarterly_revenue(request.question, request.ticker)
                        or requested_quarterly_net_income(request.question, request.ticker)
                        or requested_ttm_per(request.question)
                        or _market_chart_plan(request.question, request.ticker)
                        or _simple_commodity_request(request.question)
                        or verified_observation_request(request.question)
                    )
                ))
            ))
            layout = (
                requested_canvas_operation(request.question, selected_ids, document["blocks"])
                if not skill_messages and not connected and document is not None and request.contextMode != "answer" and not request.quote
                else None
            )
            with capture_reasoning_summaries(publish_reasoning_summary):
                if connected:
                    update, staged = await run_connected_canvas(state, request, staged, writer, skill_messages=skill_messages)
                else:
                    update = _turn_result([], layout.answer) if layout else await execute(request, writer, skill_messages=skill_messages)
            if document is not None and revision is not None:
                assert staged is not None
                result = update.pop("result")
                selected_blocks = [
                    {"id": block["id"], "title": block["title"]}
                    for block in document["blocks"] if block["id"] in selected_ids
                ]
                turn = {
                    "id": turn_id,
                    "question": request.question,
                    "status": "complete",
                    "answer": result["answer"] or "답변이 비어 있습니다.",
                    "selectedBlocks": selected_blocks,
                    "activities": activities,
                }
                if result["inlineChatProgram"]:
                    turn["inlineChatProgram"] = result["inlineChatProgram"]
                operation = {"operation": layout.operation} if layout and layout.operation else {}
                stage = "commit_draft"
                committed = await commit_draft_turn(
                    staged, [] if connected else result["patches"], selected_ids, turn, **operation,
                )
                committed_turn = committed["conversation"][-1]
                if layout:
                    result["answer"] = committed_turn["answer"]
                    writer({"type": "answer", "message": result["answer"]})
                if document.get("conversation"):
                    # One current write migrates legacy history. Older checkpoints are untouched.
                    channels = conversation_channels(
                        [*project_conversation(state), committed_turn],
                        replace=bool(state.get("messages")),
                    )
                else:
                    channels = conversation_channels([committed_turn])
                    channels["turnMetadata"] = {**state.get("turnMetadata", {}), **channels["turnMetadata"]}
                if "result" in state:
                    update["result"] = None
                update["question"] = None
                update.update(channels)
                update["canvasDocument"] = {key: value for key, value in committed.items() if key != "conversation"}
                update["canvasRevision"] = revision + 1
                receiver = managed_result_receiver.get()
                if receiver is not None:
                    receiver(result)
            if request.skillIds is not None:
                update["skillIds"] = None
            stream({"type": "done"})
            return update
        except CanvasBlockLimitError:
            log_failure("run_failed", stage=stage, reason="block_limit", turn_id=turn_id)
            raise
        except Exception as error:  # noqa: BLE001
            log_failure("run_failed", stage=stage, error_type=type(error).__name__, turn_id=turn_id)
            raise ValueError(
                "리서치 캔버스 작업을 마치지 못했습니다. 질문과 조회 조건을 확인하고 다시 시도해 주세요."
            ) from None

    return commit_turn
