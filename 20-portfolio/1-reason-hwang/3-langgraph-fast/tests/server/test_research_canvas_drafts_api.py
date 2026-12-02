import asyncio

import httpx
import pytest
from fastapi import FastAPI
from langgraph.checkpoint.memory import InMemorySaver

from graph.identifiers import RESEARCH_CANVAS_GRAPH_ID
from graph.primary_graphs.research_canvas_agent.workflow import research_canvas_agent
from server.graph_registry import GraphRegistry
from server.research_canvas import drafts
from server.run_manager import RunManager
from server.runs.runtime import Runtime


@pytest.mark.asyncio
async def test_concurrent_patches_commit_only_one_revision(monkeypatch: pytest.MonkeyPatch) -> None:
    barrier = asyncio.Barrier(2)

    async def validate(document: dict) -> dict:
        # Both requests must read revision zero before either can write.
        await barrier.wait()
        return document

    runtime = Runtime()
    saver = InMemorySaver()
    registry = GraphRegistry(saver, graphs={
        RESEARCH_CANVAS_GRAPH_ID: research_canvas_agent.builder.compile(checkpointer=saver),
    })
    runtime.manager = RunManager(runtime, registry)
    thread = await runtime.create_thread_persisted({"graph_id": RESEARCH_CANVAS_GRAPH_ID})
    monkeypatch.setattr(drafts, "runtime", runtime)
    monkeypatch.setattr(drafts, "validate_draft_document", validate)
    app = FastAPI()
    app.include_router(drafts.router)
    path = f"/research-canvas/drafts/{thread['thread_id']}"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://testserver",
    ) as client:
        async def patch(title: str) -> httpx.Response:
            return await client.patch(path, json={
                "expectedRevision": 0,
                "changes": {"id": "concurrent-draft", "title": title, "ticker": "", "blocks": [], "conversation": []},
            })

        responses = await asyncio.wait_for(asyncio.gather(patch("First"), patch("Second")), timeout=5)
        winner, conflict = sorted(responses, key=lambda response: response.status_code)
        assert winner.status_code == 200
        assert winner.json()["revision"] == 1
        assert conflict.status_code == 409
        assert conflict.json()["detail"]["code"] == "canvas_revision_conflict"
        assert conflict.json()["detail"]["revision"] == 1
        saved = await client.get(path)
        assert saved.headers["Cache-Control"] == "no-store"
        assert saved.json() == winner.json()
