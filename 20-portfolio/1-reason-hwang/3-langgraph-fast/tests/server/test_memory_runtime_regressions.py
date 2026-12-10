import asyncio
from importlib import import_module
from threading import Event
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

import settings
from server.runs.runtime import Runtime, runtime
from server.server import app


@pytest.fixture
def parity(monkeypatch):
    monkeypatch.setenv("FASTAPI_STARTUP_GRAPH_ONLY", "true")
    monkeypatch.setenv("LANGGRAPH_RUNTIME_MODE", "memory")
    monkeypatch.setenv("LANGGRAPH_MAX_ACTIVE", "1")
    monkeypatch.setenv("LANGGRAPH_MAX_QUEUED", "1")
    monkeypatch.setenv("LANGGRAPH_STREAM_BUFFER_BYTES", "1024")
    monkeypatch.delenv("ENV_PROFILE", raising=False)
    monkeypatch.setattr(settings, "_cached_settings", None)
    monkeypatch.setattr(runtime, "__dict__", Runtime().__dict__)
    original_lifespan = app.router.lifespan_context
    fixture = import_module("tests.fixtures.fastapi_parity_app")
    app.router.lifespan_context = original_lifespan
    monkeypatch.setattr(app.router, "lifespan_context", fixture.validation_lifespan)
    return fixture


@pytest.fixture
def client(parity):
    with TestClient(parity.app) as client:
        yield client


def create_thread(client):
    response = client.post("/threads", json={})
    assert response.status_code == 200, response.text
    return response.json()["thread_id"]


def fixture_run(**values):
    return {"assistant_id": "qa_parity_graph", "input": {"delay": 0, **values}}


def start_run(client, runs, **payload):
    response = client.post(runs, json={**fixture_run(), **payload})
    assert response.status_code == 200, response.text
    return response.json()["run_id"]


def stream_events(response):
    assert response.status_code == 200, response.text
    return [
        dict(line.split(": ", 1) for line in frame.splitlines())
        for frame in response.text.strip().split("\n\n")
    ]


@pytest.mark.parametrize(
    "operation", ["delete_running", "delete_pending", "reject", "capacity"]
)
def test_run_controls_preserve_active_execution(monkeypatch, operation, parity):
    entered = Event()
    release = Event()
    original = parity.complete

    async def held_complete(state):
        entered.set()
        while not release.is_set():
            await asyncio.sleep(0.01)
        return await original(state)

    monkeypatch.setattr(parity, "complete", held_complete)
    with TestClient(parity.app) as client:
        runs = f"/threads/{create_thread(client)}/runs"
        try:
            running = start_run(client, runs)
            assert entered.wait(timeout=5), "fixture graph did not enter its held node"
            pending = start_run(client, runs)
            assert client.get(f"{runs}/{running}").json()["status"] == "running"
            assert client.get(f"{runs}/{pending}").json()["status"] == "pending"

            if operation == "reject":
                rejected = client.post(
                    runs, json={**fixture_run(), "multitask_strategy": "reject"}
                )
                assert rejected.status_code == 409, rejected.text
            elif operation == "capacity":
                before = client.post("/threads/count", json={}).json()
                missing = str(uuid4())
                for path, payload in (
                    ("/runs/stream", fixture_run()),
                    ("/runs/wait", {**fixture_run(), "on_completion": "keep"}),
                    (f"/threads/{missing}/runs", {**fixture_run(), "if_not_exists": "create"}),
                ):
                    response = client.post(path, json=payload)
                    assert response.status_code == 429, response.text
                assert client.post("/threads/count", json={}).json() == before
                assert client.get(f"/threads/{missing}").status_code == 404
            else:
                status = "running" if operation == "delete_running" else "pending"
                run_id = running if status == "running" else pending
                response = client.delete(f"{runs}/{run_id}")
                assert response.status_code == 409, response.text
                assert client.get(f"{runs}/{run_id}").json()["status"] == status
        finally:
            release.set()


def test_stream_replays_events_strictly_after_cursor(client):
    runs = f"/threads/{create_thread(client)}/runs"
    run_id = start_run(client, runs, stream_mode=["custom"])
    url = f"{runs}/{run_id}/stream"
    original = stream_events(client.get(url))
    assert [event["event"] for event in original] == ["metadata", "custom", "end"]
    replayed = stream_events(client.get(url, headers={"Last-Event-ID": original[0]["id"]}))
    assert replayed == original[1:]


def test_stream_reports_gap_when_requested_events_were_evicted(client):
    runs = f"/threads/{create_thread(client)}/runs"
    run_id = start_run(
        client,
        runs,
        stream_mode=["values", "custom"],
        input={"delay": 0, "messages": [{"type": "human", "content": "A" * 2000}]},
    )
    assert client.get(f"{runs}/{run_id}/join").status_code == 200
    events = stream_events(
        client.get(f"{runs}/{run_id}/stream", headers={"Last-Event-ID": "1"})
    )
    assert [event["event"] for event in events] == ["error", "end"]
    assert "stream_buffer_gap" in events[0]["data"]


def test_copy_preserves_graph_checkpoint_and_history_independently(client):
    source = f"/threads/{create_thread(client)}"
    original = client.post(f"{source}/runs/wait", json=fixture_run())
    assert original.status_code == 200, original.text
    assert original.json()["completed"] == 1
    source_history = client.get(f"{source}/history").json()
    assert len(source_history) > 1

    copied = client.post(f"{source}/copy")
    assert copied.status_code == 200, copied.text
    clone = f"/threads/{copied.json()['thread_id']}"
    clone_history = client.get(f"{clone}/history").json()
    assert [item["values"] for item in clone_history] == [
        item["values"] for item in source_history
    ]
    assert client.get(f"{clone}/state").json()["values"]["completed"] == 1

    result = client.post(f"{clone}/runs/wait", json=fixture_run())
    assert result.status_code == 200, result.text
    assert result.json()["completed"] == 2
    assert client.get(f"{source}/state").json()["values"]["completed"] == 1
