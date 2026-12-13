# ruff: noqa: B008
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import StreamingResponse

from server.runs.runtime import runtime

router = APIRouter(prefix="/threads/{thread_id}", tags=["Streaming"])


@router.post("/stream/events")
async def protocol_events(thread_id: str, payload: dict[str, Any] = Body(...), once: bool = False):
    if getattr(runtime.manager,"durable",False):
        raise HTTPException(501,"Legacy protocol streaming is not supported; use runs APIs")
    await runtime.ensure_thread(thread_id)
    channels = payload.get("channels")
    if not isinstance(channels, list) or not channels:
        raise HTTPException(status_code=400, detail="channels must be a non-empty array")
    since = payload.get("since", 0)
    namespaces = payload.get("namespaces", [[]])
    depth = payload.get("depth")
    if type(since) is not int or since < 0 or (depth is not None and (type(depth) is not int or depth < 0)):
        raise HTTPException(422, "Invalid stream cursor or depth")
    if not isinstance(namespaces, list) or any(
        not isinstance(prefix, list) or not all(isinstance(part, str) for part in prefix)
        for prefix in namespaces
    ):
        raise HTTPException(422, "Invalid stream namespaces")
    names = [item.get("channel") if isinstance(item, dict) else item for item in channels]
    if not all(isinstance(name, str) and name for name in names):
        raise HTTPException(422, "Invalid stream channels")
    allowed = set(names)

    def matches(event, groups):
        name = event["method"]
        channel = "messages" if name == "messages-tuple" else name
        if not (allowed & {"*", name, channel} or "lifecycle" in allowed & groups):
            return False
        namespace = event["params"]["namespace"]
        return any(
            namespace[:len(prefix)] == prefix
            and (depth is None or len(namespace) - len(prefix) <= depth)
            for prefix in namespaces
        )

    stream = runtime.thread_events(thread_id).stream(since, matches, protocol=True, once=once)
    return StreamingResponse(stream, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/commands")
async def protocol_command(thread_id: str, payload: dict[str, Any] = Body(...)):
    if getattr(runtime.manager,"durable",False):
        raise HTTPException(501,"Legacy protocol streaming is not supported; use runs APIs")
    await runtime.ensure_thread(thread_id)
    if "id" not in payload or "method" not in payload:
        raise HTTPException(status_code=400, detail="id and method are required")
    method = payload["method"]
    params = payload.get("params") or {}
    try:
        if method == "run.start":
            if not params.get("assistant_id"):
                raise HTTPException(status_code=400, detail="assistant_id is required")
            run, _ = await runtime.create_run(thread_id, params)
            result: Any = {"run_id": run["run_id"]}
        elif method == "input.respond":
            state = await runtime.add_state_persisted(
                thread_id, params.get("input"), "input.respond"
            )
            result = {"checkpoint": state["checkpoint"]}
        elif method == "agent.getTree":
            result = {"thread_id": thread_id, "nodes": []}
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported command method: {method}")
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=f"Missing parameter: {exc.args[0]}") from exc
    return {"type": "response", "id": payload["id"], "result": result}
