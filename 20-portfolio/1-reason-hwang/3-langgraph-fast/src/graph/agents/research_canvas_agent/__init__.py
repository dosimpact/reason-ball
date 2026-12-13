"""Research Canvas HTTP contracts and turn boundaries."""

from typing import TYPE_CHECKING

from domains.research_canvas.valuation import ValuationRequest, value_scenario

from .nodes.conversation import (
    conversation_channels,
    managed_result_receiver,
    project_conversation,
    validate_turn_ids,
)
from .nodes.draft_document import normalize_draft_ticker, validate_draft_document

if TYPE_CHECKING:
    from .nodes.turn_nodes import FINALIZE_RESEARCH_NODE, SKILL_METADATA_NODE
    from .state import ResearchCanvasInput

__all__ = [
    "FINALIZE_RESEARCH_NODE",
    "SKILL_METADATA_NODE",
    "ResearchCanvasInput",
    "ValuationRequest",
    "conversation_channels",
    "managed_result_receiver",
    "normalize_draft_ticker",
    "project_conversation",
    "validate_draft_document",
    "validate_turn_ids",
    "value_scenario",
]


def __getattr__(name: str):
    # Projecting saved messages must not load the turn execution runtime.
    if name == "ResearchCanvasInput":
        from .state import ResearchCanvasInput

        return ResearchCanvasInput
    if name in {"FINALIZE_RESEARCH_NODE", "SKILL_METADATA_NODE"}:
        from .nodes import turn_nodes

        return getattr(turn_nodes, name)
    raise AttributeError(name)
