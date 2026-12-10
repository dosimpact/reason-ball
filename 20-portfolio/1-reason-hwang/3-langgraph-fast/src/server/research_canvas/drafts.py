"""Read and update the Research Canvas draft checkpoint."""
from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from graph.primary_graphs.research_canvas_agent.conversation import validate_turn_ids
from graph.primary_graphs.research_canvas_agent.draft_document import (
    normalize_draft_ticker,
    validate_draft_document,
)
from server.runs.runtime import runtime

router = APIRouter(prefix="/research-canvas/drafts", tags=["Research Canvas"])
DRAFT_FIELDS = {"id", "title", "ticker", "blocks", "conversation", "program", "state", "queryData", "threadId"}
OPTIONAL_FIELDS = {"program", "state", "queryData"}
NO_STORE = {"Cache-Control": "no-store"}


class DraftPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedRevision: int = Field(strict=True, ge=0)
    changes: dict[str, Any]


async def canonical_patch(
    thread_id: str, current: dict[str, Any], changes: dict[str, Any],
) -> dict[str, Any]:
    if changes.keys() - DRAFT_FIELDS:
        raise HTTPException(422, "Unknown Research Canvas draft fields")
    if "id" in current and changes.get("id", current["id"]) != current["id"]:
        raise HTTPException(422, "Research Canvas document ID is immutable")
    # Resolve historical conflicts before applying a new state replacement.
    # Older clients can still send ticker in changes, where it takes precedence.
    candidate = normalize_draft_ticker({
        **normalize_draft_ticker(current), **changes, "threadId": thread_id,
    })
    for field in OPTIONAL_FIELDS:
        if candidate.get(field) is None:
            candidate.pop(field, None)
    try:
        if len(json.dumps(candidate, ensure_ascii=False, allow_nan=False).encode()) > 16 * 1024 * 1024:
            raise HTTPException(413, "Research Canvas draft is too large")
        document = await validate_draft_document(candidate)
        validate_turn_ids(document["conversation"])
        return document
    except (ValueError, RecursionError) as error:
        raise HTTPException(422, str(error)) from error
    except httpx.HTTPError as error:
        raise HTTPException(502, "Research Canvas draft validator is unavailable") from error


def normalize_thread_id(thread_id: str) -> str:
    if runtime.thread_repository is None:
        return thread_id
    try:
        return str(UUID(thread_id))
    except ValueError as error:
        raise HTTPException(404, "Research Canvas thread not found", headers=NO_STORE) from error


@router.get("/{thread_id}")
async def get_draft(thread_id: str, response: Response):
    document, revision = await runtime.read_canvas_draft(normalize_thread_id(thread_id))
    if document is None:
        raise HTTPException(404, "Research Canvas draft not found", headers=NO_STORE)
    response.headers.update(NO_STORE)
    return {"document": normalize_draft_ticker(document), "revision": revision}


@router.patch("/{thread_id}")
async def patch_draft(thread_id: str, payload: DraftPatch):
    tid = normalize_thread_id(thread_id)
    current, revision = await runtime.read_canvas_draft(tid, payload.expectedRevision)
    document = await canonical_patch(tid, current or {}, payload.changes)
    return await runtime.write_canvas_draft(tid, revision, document)
