# ruff: noqa: B008
from __future__ import annotations

from copy import deepcopy
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Body, Header, HTTPException, Query, Response
from fastapi.responses import StreamingResponse

from server.runs.runtime import runtime, utc_now

router = APIRouter(prefix="/threads", tags=["Threads"])


def _matches(item: dict[str, Any], filters: dict[str, Any]) -> bool:
    if filters.get("ids") and item["thread_id"] not in filters["ids"]:
        return False
    if filters.get("status") and item["status"] != filters["status"]:
        return False
    for field in ("metadata", "values"):
        expected = filters.get(field) or {}
        actual = item.get(field) or {}
        if any(actual.get(key) != value for key, value in expected.items()):
            return False
    return True


@router.post("")
async def create_thread(payload: dict[str, Any] = Body(default_factory=dict)):
    return await runtime.create_thread_persisted(payload)


@router.post("/search")
async def search_threads(payload: dict[str, Any] = Body(default_factory=dict)):
    if runtime.thread_repository is not None:
        rows = await runtime.thread_repository.search(payload)
        items = [runtime._thread_row(row) for row in rows]
        runtime.threads.update({item["thread_id"]: item for item in items})
    else:
        items = [thread for thread in runtime.threads.values() if _matches(thread, payload)]
        sort_by = payload.get("sort_by", "created_at")
        items.sort(key=lambda value: value.get(sort_by, ""), reverse=payload.get("sort_order", "desc") == "desc")
        offset, limit = payload.get("offset", 0), payload.get("limit", 10)
        items = items[offset:offset + limit]
    if payload.get("select"):
        items = [{key: item[key] for key in payload["select"] if key in item} for item in items]
    return items


@router.post("/count")
async def count_threads(payload: dict[str, Any] = Body(default_factory=dict)) -> int:
    if runtime.thread_repository is not None:
        return await runtime.thread_repository.count(payload)
    return sum(_matches(thread, payload) for thread in runtime.threads.values())


@router.post("/prune")
async def prune_threads(payload: dict[str, Any] = Body(...)):
    strategy = payload.get("strategy", "delete")
    if strategy not in ("delete", "keep_latest"):
        raise HTTPException(422, "Unsupported thread prune strategy")
    if getattr(runtime.manager,"durable",False):
        if payload.get("strategy","delete")!="delete":
            raise HTTPException(501,"Checkpoint pruning is not supported in PostgreSQL runtime mode")
        for tid in payload.get("thread_ids",[]):
            await runtime.manager.delete_thread(tid)
        return {"pruned_count":len(payload.get("thread_ids",[]))}
    count = 0
    for thread_id in payload.get("thread_ids", []):
        try:
            await runtime.ensure_thread(thread_id)
        except Exception as exc:
            if getattr(exc, "status_code", None) == 404:
                continue
            raise
        if thread_id not in runtime.threads:
            continue
        if strategy == "delete" and runtime.manager is not None:
            await runtime.manager.delete_thread(thread_id)
        elif runtime.manager is not None:
            await runtime.manager.prune_thread(thread_id)
        elif strategy == "delete":
            if runtime.run_repository is not None:
                await runtime.run_repository.delete_for_thread(thread_id)
            if runtime.thread_repository is not None:
                await runtime.thread_repository.delete(thread_id)
            runtime.threads.pop(thread_id, None)
            runtime.states.pop(thread_id, None)
            runtime.close_thread_events(thread_id)
        else:
            history = runtime.states.get(thread_id, [])
            runtime.states[thread_id] = history[-1:] if history else []
            await runtime.persist_thread(runtime.threads[thread_id])
        count += 1
    return {"pruned_count": count}


@router.get("/{thread_id}/state")
async def latest_state(thread_id: str, subgraphs: bool = False):
    if runtime.manager is not None:
        await runtime.ensure_thread(thread_id)
        return await runtime.manager.state(thread_id, subgraphs=subgraphs)
    return await runtime.state_from_storage(thread_id)


@router.post("/{thread_id}/state")
async def update_state(thread_id: str, payload: dict[str, Any] = Body(default_factory=dict)):
    state = await runtime.add_state_persisted(
        thread_id, payload.get("values"), payload.get("as_node"), payload.get("checkpoint")
    )
    return {"checkpoint": state["checkpoint"]}


@router.get("/{thread_id}/state/{checkpoint_id}")
async def state_at_checkpoint(thread_id: str, checkpoint_id: str, subgraphs: bool = False):
    if runtime.manager is not None:
        await runtime.ensure_thread(thread_id)
        return await runtime.manager.state(thread_id, checkpoint_id, subgraphs=subgraphs)
    return await runtime.state_from_storage(thread_id, checkpoint_id)


@router.post("/{thread_id}/state/checkpoint")
async def state_for_checkpoint(thread_id: str, payload: dict[str, Any] = Body(...)):
    await runtime.ensure_thread(thread_id)
    checkpoint_id = (payload.get("checkpoint") or {}).get("checkpoint_id")
    return await runtime.state_from_storage(thread_id, checkpoint_id)


@router.get("/{thread_id}/history")
async def history(thread_id: str, limit: int = 10, before: str | None = None):
    return await runtime.history_from_storage(thread_id, limit=limit, before=before)


@router.post("/{thread_id}/history")
async def history_post(thread_id: str, payload: dict[str, Any] = Body(default_factory=dict)):
    before = (payload.get("before") or {}).get("checkpoint_id")
    return await runtime.history_from_storage(
        thread_id, limit=payload.get("limit", 1), before=before,
        metadata=payload.get("metadata") or None,
    )


@router.post("/{thread_id}/copy")
async def copy_thread(thread_id: str):
    if getattr(runtime.manager,"durable",False):
        raise HTTPException(501,"Checkpoint copy is outside the multi-worker runtime contract")
    if runtime.manager is not None:
        return await runtime.manager.copy_thread(thread_id)
    source = await runtime.ensure_thread(thread_id)
    copy = await runtime.create_thread_persisted({"metadata": deepcopy(source.get("metadata", {}))})
    copy["values"] = deepcopy(source.get("values", {}))
    runtime.states[copy["thread_id"]] = deepcopy(runtime.states.get(thread_id, []))
    for state in runtime.states[copy["thread_id"]]:
        state["checkpoint"]["thread_id"] = copy["thread_id"]
        state["checkpoint"]["checkpoint_id"] = str(uuid4())
    await runtime.persist_thread(copy)
    return copy


@router.get("/{thread_id}")
async def get_thread(thread_id: str, include: str | None = None):
    thread = deepcopy(await runtime.ensure_thread(thread_id))
    if include != "ttl":
        thread.pop("ttl", None)
    return thread


@router.delete("/{thread_id}", status_code=204, response_class=Response)
async def delete_thread(thread_id: str):
    if runtime.manager is not None:
        await runtime.manager.delete_thread(thread_id)
        return Response(status_code=204)
    await runtime.ensure_thread(thread_id)
    if runtime.run_repository is not None:
        await runtime.run_repository.delete_for_thread(thread_id)
    if runtime.thread_repository is not None:
        await runtime.thread_repository.delete(thread_id)
    runtime.threads.pop(thread_id, None)
    runtime.states.pop(thread_id, None)
    runtime.close_thread_events(thread_id)
    for run_id in [key for key, run in runtime.runs.items() if run["thread_id"] == thread_id]:
        runtime.runs.pop(run_id, None)
        runtime.run_results.pop(run_id, None)
    return Response(status_code=204)


@router.patch("/{thread_id}")
async def patch_thread(thread_id: str, payload: dict[str, Any] = Body(default_factory=dict)):
    if getattr(runtime.manager,"durable",False):
        return await runtime.manager.patch_thread(thread_id,payload)
    thread = await runtime.ensure_thread(thread_id)
    incoming = payload.get("metadata") or {}
    if "graph_id" in incoming and incoming["graph_id"] != thread["metadata"].get("graph_id"):
        raise HTTPException(409, "Thread graph association is immutable")
    thread["metadata"].update(incoming)
    if "ttl" in payload:
        thread["ttl"] = deepcopy(payload["ttl"])
    thread["updated_at"] = utc_now()
    await runtime.persist_thread(thread)
    return thread


@router.get("/{thread_id}/stream")
async def join_thread_stream(
    thread_id: str, last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    stream_modes: list[str] = Query(default=["run_modes"]),
    once: bool = False,
):
    if getattr(runtime.manager,"durable",False):
        raise HTTPException(501,"Thread-wide streaming is not supported; use run-specific stream with Last-Event-ID")
    await runtime.ensure_thread(thread_id)
    cursor = 0
    if last_event_id is not None and last_event_id not in {"-", "-1"}:
        try:
            cursor = int(last_event_id)
        except ValueError as error:
            raise HTTPException(422, "Invalid Last-Event-ID") from error
        if cursor < 0:
            raise HTTPException(422, "Invalid Last-Event-ID")
    modes = set(stream_modes)
    if modes - {"run_modes", "lifecycle", "state_update"}:
        raise HTTPException(422, "Unsupported thread stream mode")
    stream = runtime.thread_events(thread_id).stream(cursor, lambda _, groups: bool(modes & groups), once=once)
    return StreamingResponse(stream, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/{thread_id}/runtime/review")
async def review_thread(thread_id: str,payload: dict[str, Any] = Body(...)):
    if not getattr(runtime.manager,"durable",False):
        raise HTTPException(501,"Runtime review requires PostgreSQL runtime mode")
    reason=payload.get("reason")
    if payload.get("acknowledge") is not True or not isinstance(reason,str) or not 1<=len(reason.strip())<=500:
        raise HTTPException(422,"Explicit acknowledge=true and reason(1..500) are required")
    await runtime.ensure_thread(thread_id)
    return await runtime.manager.queue.review(thread_id,reason.strip())
