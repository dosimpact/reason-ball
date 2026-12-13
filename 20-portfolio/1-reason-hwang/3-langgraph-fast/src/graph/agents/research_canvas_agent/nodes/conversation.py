"""Translate checkpoint messages to the Research Canvas conversation wire format."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextvars import ContextVar
from typing import TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, RemoveMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES

managed_result_receiver: ContextVar[Callable[[dict], None] | None] = ContextVar(
    "research_canvas_managed_result_receiver", default=None,
)

TURN_METADATA_FIELDS = (
    "status", "selectedBlocks", "inlineChatProgram", "inlineChatState", "activities", "error",
)
LEGACY_ID_MISSING = "legacyIdMissing"


class ConversationChannels(TypedDict):
    messages: list[BaseMessage]
    turnMetadata: dict[str, dict]


def _legacy_metadata(turn: dict) -> dict:
    metadata = {key: turn[key] for key in TURN_METADATA_FIELDS if key in turn}
    for key, alias in (("inlineChatProgram", "answerProgram"), ("inlineChatState", "answerState")):
        if key not in metadata and alias in turn:
            metadata[key] = turn[alias]
    summary = turn.get("reasoningSummary")
    activities = metadata.get("activities", [])
    if isinstance(summary, str) and summary.strip() and not any(
        item.get("type") == "reasoning_summary" for item in activities
    ):
        metadata["activities"] = [
            *activities, {"type": "reasoning_summary", "id": "legacy-reasoning-summary", "summary": summary},
        ]
    return metadata


def validate_turn_ids(conversation: list[dict]) -> None:
    ids = [turn["id"] for turn in conversation if turn.get("id") is not None]
    if len(ids) != len(set(ids)):
        raise ValueError("Conversation turn IDs must be unique")


def _identified_turns(conversation: list[dict]) -> Iterator[tuple[str, dict]]:
    last_index = {turn["id"]: i for i, turn in enumerate(conversation) if turn.get("id") is not None}
    for index, turn in enumerate(conversation):
        turn_id = turn.get("id")
        if turn_id is not None and last_index[turn_id] != index:
            # Keep the final occurrence addressable by its old ID. Recover earlier
            # rows from historical documents using the existing ID-less format.
            turn = {key: value for key, value in turn.items() if key != "id"}
            turn_id = None
        if turn_id is None:
            turn_id = f"legacy-turn:{index}"
            while turn_id in last_index:
                turn_id += ":"
        yield turn_id, turn


def project_conversation(values: Mapping) -> list[dict]:
    """Read historical turns and the current message/metadata channels in display order."""
    document = values.get("canvasDocument") or {}
    turns = {
        turn_id: {
            **({"id": turn["id"]} if "id" in turn else {}),
            "question": turn["question"],
            **({"answer": turn["answer"]} if "answer" in turn else {}),
            **_legacy_metadata(turn),
        }
        for turn_id, turn in _identified_turns(document.get("conversation", []))
    }
    messages = {}
    for message in values.get("messages", []):
        if isinstance(message, BaseMessage):
            message_id, kind, content = message.id, message.type, message.content
        elif isinstance(message, Mapping):
            message_id, kind, content = message.get("id"), message.get("type"), message.get("content")
        else:
            continue
        if not isinstance(message_id, str) or not isinstance(content, str):
            continue
        turn_id, _, suffix = message_id.rpartition(":")
        match kind, suffix:
            case "human", "user":
                messages.setdefault(turn_id, {})["question"] = content
            case "ai", "assistant":
                messages.setdefault(turn_id, {})["answer"] = content

    turn_metadata = values.get("turnMetadata", {})
    for turn_id, texts in messages.items():
        if "question" not in texts:
            continue
        metadata = turn_metadata.get(turn_id, {})
        identity = {} if metadata.get(LEGACY_ID_MISSING) else {"id": turn_id}
        # A current turn replaces the historical row, including an intentionally absent answer.
        turns[turn_id] = {**identity, **texts, **_legacy_metadata(metadata)}
    return list(turns.values())


def conversation_channels(conversation: list[dict], *, replace: bool = False) -> ConversationChannels:
    """Encode API turns without storing question or answer text in metadata."""
    validate_turn_ids(conversation)
    messages: dict[str, BaseMessage] = {}
    metadata = {}
    for turn_id, turn in _identified_turns(conversation):
        user_id, assistant_id = f"{turn_id}:user", f"{turn_id}:assistant"
        messages[user_id] = HumanMessage(id=user_id, content=turn["question"])
        if turn.get("answer") is not None:
            messages[assistant_id] = AIMessage(id=assistant_id, content=turn["answer"])
        else:
            messages.pop(assistant_id, None)
        metadata[turn_id] = _legacy_metadata(turn)
        if "id" not in turn:
            metadata[turn_id][LEGACY_ID_MISSING] = True
    reset = [RemoveMessage(id=REMOVE_ALL_MESSAGES)] if replace else []
    return {"messages": [*reset, *messages.values()], "turnMetadata": metadata}
