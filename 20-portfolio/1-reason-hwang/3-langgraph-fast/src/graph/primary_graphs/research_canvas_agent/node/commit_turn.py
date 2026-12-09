"""Commit a validated Research Canvas turn and publish completion."""

from __future__ import annotations

from langgraph.config import get_stream_writer
from langgraph.types import Command

from ..conversation import (
    conversation_channels,
    managed_result_receiver,
    project_conversation,
)
from ..diagnostics import log_failure
from ..draft_document import commit_draft_turn
from ..schemas import CanvasBlockLimitError
from ..state import ResearchCanvasState
from .prepare_turn import prepare_turn


def build_commit_turn(skill_metadata_node):
    async def commit_turn(state: ResearchCanvasState):
        prepare_turn(state)
        pending = state.get("pendingCanvasTurn")
        if pending is None:
            # Older checkpoints entered commit before the result was prepared.
            return Command(goto=skill_metadata_node)
        document = state.get("canvasDocument")
        revision = state.get("canvasRevision")
        turn_id = state.get("turnId")
        stream = get_stream_writer()
        update = dict(pending["update"])
        try:
            if document is not None and revision is not None:
                assert pending["staged"] is not None
                result = dict(update.pop("result"))
                selected_blocks = [
                    {"id": block["id"], "title": block["title"]}
                    for block in document["blocks"] if block["id"] in pending["selectedIds"]
                ]
                turn = {
                    "id": turn_id,
                    "question": pending["question"],
                    "status": "complete",
                    "answer": result["answer"] or "답변이 비어 있습니다.",
                    "selectedBlocks": selected_blocks,
                    "activities": pending["activities"],
                }
                if result["inlineChatProgram"]:
                    turn["inlineChatProgram"] = result["inlineChatProgram"]
                operation = {"operation": pending["operation"]} if pending["operation"] else {}
                committed = await commit_draft_turn(
                    pending["staged"], [] if pending["connected"] else result["patches"],
                    pending["selectedIds"], turn, **operation,
                )
                committed_turn = committed["conversation"][-1]
                if pending["layout"]:
                    result["answer"] = committed_turn["answer"]
                    stream({"type": "answer", "message": result["answer"]})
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
            if state.get("skillIds") is not None:
                update["skillIds"] = None
            stream({"type": "done"})
            return {**update, "pendingCanvasTurn": None}
        except CanvasBlockLimitError:
            log_failure("run_failed", stage="commit_draft", reason="block_limit", turn_id=turn_id)
            raise
        except Exception as error:  # noqa: BLE001
            log_failure("run_failed", stage="commit_draft", error_type=type(error).__name__, turn_id=turn_id)
            raise ValueError(
                "리서치 캔버스 작업을 마치지 못했습니다. 질문과 조회 조건을 확인하고 다시 시도해 주세요."
            ) from None

    return commit_turn
