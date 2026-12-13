import asyncio
import json
from importlib import import_module
from threading import Event
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

import settings
from server.runs.runtime import Runtime, runtime
from server.server import app
from tests.server.test_threads_runs_api import (
    MemoryRunRepository,
    MemoryThreadRepository,
)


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


@pytest.mark.parametrize("path", ["/runs/wait", "/runs/stream"])
def test_stateless_delete_releases_thread_run_and_checkpoints(client, path):
    threads, runs = MemoryThreadRepository(), MemoryRunRepository()
    assert client.portal is not None
    client.portal.call(runtime.set_repositories, threads, runs)
    kept = client.post("/runs/wait", json={**fixture_run(), "on_completion": "keep"})
    assert kept.json()["completed"] == 1
    kept_id = next(iter(runs.rows))
    existing_storage = set(runtime.manager.registry.checkpointer.storage)

    response = client.post(path, json=fixture_run())
    if path.endswith("stream"):
        events = stream_events(response)
        assert events[0]["event"] == "metadata"
        assert events[-1]["event"] == "end"
        assert json.loads(events[-2]["data"])["completed"] == 1
        deleted_run = json.loads(events[0]["data"])["run_id"]
        assert deleted_run not in runtime.manager.logs
    else:
        assert response.status_code == 200
        assert response.json()["completed"] == 1

    saver = runtime.manager.registry.checkpointer
    assert set(saver.storage) == existing_storage
    assert {key[0] for key in saver.writes} <= existing_storage
    assert {key[0] for key in saver.blobs} <= existing_storage
    assert set(runs.rows) == set(runtime.runs) == set(runtime.run_results) == {kept_id}
    assert set(threads.rows) == set(runtime.threads) == existing_storage


def test_keep_latest_prunes_saver_and_can_continue_running(client):
    thread = f"/threads/{create_thread(client)}"
    for expected in (1, 2):
        assert client.post(f"{thread}/runs/wait", json=fixture_run()).json()["completed"] == expected
    history = client.get(f"{thread}/history").json()
    assert len(history) > 1

    tid = thread.rsplit("/", 1)[1]
    result = client.post("/threads/prune", json={"thread_ids": [tid], "strategy": "keep_latest"})
    assert result.status_code == 200
    assert result.json() == {"pruned_count": 1}
    assert client.get(f"{thread}/history").json() == [{**history[0], "parent_checkpoint": None}]
    assert client.get(f"{thread}/state/{history[-1]['checkpoint']['checkpoint_id']}").status_code == 404
    assert client.post(f"{thread}/runs/wait", json=fixture_run()).json()["completed"] == 3


def test_repository_backed_cancel_publishes_one_end_event(monkeypatch, parity):
    entered = Event()

    async def held_complete(_state):
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(parity, "complete", held_complete)
    with TestClient(parity.app) as client:
        assert client.portal is not None
        client.portal.call(runtime.set_repositories, MemoryThreadRepository(), MemoryRunRepository())
        runs = f"/threads/{create_thread(client)}/runs"
        url = f"{runs}/{start_run(client, runs)}"
        assert entered.wait(5)
        for _attempt in range(2):
            response = client.post(f"{url}/cancel?wait=true")
            assert response.status_code == 200
            assert response.json()["status"] == "interrupted"
        events = stream_events(client.get(f"{url}/stream"))
        terminal = [item for item in events if item["event"] == "end"]
        assert len(terminal) == 1
        replay = client.get(f"{url}/stream", headers={"Last-Event-ID": terminal[0]["id"]})
        assert replay.status_code == 200
        assert replay.content == b""


@pytest.mark.asyncio
@pytest.mark.parametrize("protocol", [False, True])
async def test_open_thread_stream_receives_future_runs_until_disconnect(monkeypatch, parity, protocol):
    monkeypatch.setenv("LANGGRAPH_STREAM_BUFFER_BYTES", str(64 * 1024))
    async with (
        parity.app.router.lifespan_context(parity.app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=parity.app), base_url="http://test") as client,
    ):
        created = await client.post("/threads", json={})
        thread = f"/threads/{created.json()['thread_id']}"
        incoming = asyncio.Queue()
        outgoing = asyncio.Queue()
        incoming.put_nowait({"type": "http.request", "body": b'{"channels":["custom"]}' if protocol else b""})
        path = thread + ("/stream/events" if protocol else "/stream")
        scope = {
            "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1", "scheme": "http", "path": path,
            "method": "POST" if protocol else "GET", "query_string": b"",
            "headers": [(b"content-type", b"application/json")],
        }
        stream = asyncio.create_task(parity.app(scope, incoming.get, outgoing.put))
        last_id = 0
        try:
            started = await asyncio.wait_for(outgoing.get(), 3)
            assert started["status"] == 200
            for expected in (1, 2):
                result = await client.post(f"{thread}/runs/wait", json={**fixture_run(), "stream_mode": ["custom"]})
                assert result.json()["completed"] == expected
                event_names = ["custom"] if protocol else ["metadata", "custom", "end"]
                for name in event_names:
                    frame = await asyncio.wait_for(outgoing.get(), 3)
                    assert frame["more_body"]
                    assert f"event: {name}\n".encode() in frame["body"]
                    last_id = int(frame["body"].split(b"\n", 1)[0].removeprefix(b"id: "))
                    if protocol:
                        envelope = json.loads(frame["body"].split(b"data: ")[1])
                        assert envelope["method"] == "custom"
                        assert envelope["seq"] == last_id
                assert not stream.done()
            if protocol:
                snapshot = await client.post(f"{thread}/stream/events?once=true", json={
                    "channels": ["custom"], "since": last_id,
                })
            else:
                snapshot = await client.get(f"{thread}/stream?once=true", headers={"Last-Event-ID": str(last_id)})
            assert snapshot.status_code == 200
            assert snapshot.content == b""
        finally:
            incoming.put_nowait({"type": "http.disconnect"})
            await asyncio.wait_for(stream, 3)
