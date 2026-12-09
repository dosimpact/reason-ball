"""Validate a saved turn before doing any work."""

from __future__ import annotations

from ..conversation import project_conversation
from ..state import ResearchCanvasState


def prepare_turn(state: ResearchCanvasState) -> ResearchCanvasState:
    document = state.get("canvasDocument")
    revision = state.get("canvasRevision")
    expected_revision = state.get("expectedRevision")
    turn_id = state.get("turnId")
    if document is not None:
        if type(expected_revision) is not int or revision != expected_revision:
            raise ValueError("리서치 캔버스 작업본이 변경되었습니다. 최신 작업본을 불러온 뒤 다시 시도해 주세요.")
        if not isinstance(turn_id, str) or not turn_id.strip() or len(turn_id) > 120:
            raise ValueError("리서치 캔버스 대화 ID를 확인해 주세요.")
        if turn_id in state.get("turnMetadata", {}) or any(
            turn.get("id") == turn_id for turn in project_conversation(state)
        ):
            raise ValueError("이미 완료된 리서치 캔버스 대화입니다.")
    elif expected_revision is not None or turn_id is not None:
        raise ValueError("리서치 캔버스 작업본을 찾을 수 없습니다. 작업본을 다시 불러와 주세요.")
    return {"pendingCanvasTurn": None}
