"""Validate draft documents with the Host's OpenUI parser and patch merger."""

import os
import re
from typing import Literal

import httpx

from .tools.editing.layout_operations import CanvasOperation


def draft_symbol(value: object) -> str | None:
    if isinstance(value, dict):
        value = value.get("value")
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9.^=_-]{1,24}", value.strip()):
        return value.strip()
    return None


def normalize_draft_ticker(document: dict) -> dict:
    """Keep the effective editable ticker previously used by the UI and AI."""
    normalized = {key: value for key, value in document.items() if key != "ticker"}
    state = document.get("state")
    if state is not None and not isinstance(state, dict):
        return normalized  # Leave malformed state for the Host validator to reject.
    ticker = draft_symbol(document.get("ticker")) or draft_symbol((state or {}).get("$ticker"))
    if ticker:
        normalized["state"] = {**(state or {}), "$ticker": ticker}
    elif state and "$ticker" in state:
        normalized["state"] = {key: value for key, value in state.items() if key != "$ticker"}
    return normalized


async def _validate_draft(mode: Literal["validate", "stage", "commit"], document: dict, **fields) -> dict:
    url = os.getenv("SEC_CHAT_UI_VALIDATOR_URL", "http://127.0.0.1:2800/api/sec-ui/validate")
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            url, json={"researchCanvasDraft": {"mode": mode, "document": document, **fields}},
        )
        if response.status_code == 422:
            if mode == "stage":
                try:
                    detail = response.json()["errors"][0]
                except (ValueError, TypeError, KeyError, IndexError):
                    detail = None
                if isinstance(detail, str) and 0 < len(detail) <= 200 and detail.isprintable():
                    raise ValueError(detail)
            raise ValueError("리서치 캔버스 작업본을 검증하지 못했습니다.")
        response.raise_for_status()
    try:
        result = response.json()["document"]
    except (KeyError, TypeError, ValueError) as error:
        raise httpx.RemoteProtocolError("Host returned an invalid Research Canvas draft") from error
    if not isinstance(result, dict):
        raise httpx.RemoteProtocolError("Host returned an invalid Research Canvas draft")
    return result


async def validate_draft_document(document: dict) -> dict:
    return await _validate_draft("validate", document)


async def stage_draft_edits(document: dict, edits: list[dict], selected_ids: list[str]) -> dict:
    return await _validate_draft("stage", document, edits=edits, selectedIds=selected_ids)


async def commit_draft_turn(
    document: dict, patches: list[dict], selected_ids: list[str], turn: dict,
    *, operation: CanvasOperation | None = None,
) -> dict:
    fields = {"operation": operation} if operation is not None else {}
    return await _validate_draft(
        "commit", document, patches=patches, selectedIds=selected_ids, turn=turn, **fields,
    )
