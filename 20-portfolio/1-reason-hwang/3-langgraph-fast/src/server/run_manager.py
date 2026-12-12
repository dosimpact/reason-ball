"""Single-process graph tasks; subscribers disconnect without cancelling execution."""
from __future__ import annotations

import asyncio
import json
import os
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from copy import deepcopy

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from langgraph.channels import DeltaChannel
from langgraph.checkpoint.memory import InMemorySaver

from domains.research_canvas.skill_catalog import skill_ids_adapter, validate_skill_ids
from graph.agents.research_canvas_agent import (
    conversation_channels,
    project_conversation,
)
from graph.identifiers import (
    LEGACY_RESEARCH_CANVAS_EXECUTE_NODE,
    LEGACY_RESEARCH_CANVAS_TURN_NODE,
    RESEARCH_CANVAS_COMMIT_NODE,
    RESEARCH_CANVAS_GRAPH_ID,
    RESEARCH_CANVAS_PREPARE_NODE,
    same_graph,
)
from server.checkpoints import keep_latest_in_memory
from server.research_canvas.responses import (
    canvas_run_response,
    capture_canvas_result,
    draft_response,
    public_graph_diagnostics,
    public_graph_values,
    with_canvas_result,
)

DRAFT_CHANNELS = {"canvasDocument", "canvasRevision", "messages", "turnMetadata", "result", "pendingCanvasTurn", "canvasTurnRuntime"}


def prepare_canvas_run(graph_id, payload, assistant_config):
    if not same_graph(graph_id, RESEARCH_CANVAS_GRAPH_ID):
        return payload
    from graph.agents.research_canvas_agent import ResearchCanvasInput

    for config in (assistant_config, payload.get("config")):
        if config is not None and not isinstance(config, dict):
            raise HTTPException(422, "Research Canvas run config must be an object")
        configurable = (config or {}).get("configurable") or {}
        if not isinstance(configurable, dict):
            raise HTTPException(422, "Research Canvas configurable values must be an object")
        if any(key.startswith(("checkpoint", "__pregel")) for key in configurable):
            raise HTTPException(422, "Research Canvas runs require the latest checkpoint")
    run_input = payload.get("input")
    if run_input is not None and not isinstance(run_input, dict):
        raise HTTPException(422, "Research Canvas run input must be an object")
    if DRAFT_CHANNELS & (run_input or {}).keys():
        raise HTTPException(422, "Research Canvas drafts require the draft API")
    skill_ids = (run_input or {}).get("skillIds")
    if skill_ids is not None:
        try:
            validate_skill_ids(skill_ids_adapter.validate_python(skill_ids))
        except ValueError as error:
            raise HTTPException(422, "Invalid Research Canvas skill selection") from error
    # Failed runs can leave prior input in their checkpoint. Reset omitted fields.
    input_with_defaults = dict.fromkeys(ResearchCanvasInput.__annotations__)
    input_with_defaults.update(run_input or {})
    payload = {**payload, "input": input_with_defaults}
    from graph.agents.research_canvas_agent import (
        FINALIZE_RESEARCH_NODE,
        SKILL_METADATA_NODE,
    )

    for flag, boundary, execute_boundaries in (
        ("interrupt_before", RESEARCH_CANVAS_PREPARE_NODE, [SKILL_METADATA_NODE]),
        ("interrupt_after", RESEARCH_CANVAS_COMMIT_NODE, [FINALIZE_RESEARCH_NODE]),
    ):
        nodes = payload.get(flag)
        # Older names continue to select the same turn or staging boundary.
        if nodes in ("*", LEGACY_RESEARCH_CANVAS_TURN_NODE):
            payload[flag] = [boundary]
        elif nodes == LEGACY_RESEARCH_CANVAS_EXECUTE_NODE:
            payload[flag] = execute_boundaries
        elif isinstance(nodes, list):
            aliases = {LEGACY_RESEARCH_CANVAS_TURN_NODE: [boundary],
                       LEGACY_RESEARCH_CANVAS_EXECUTE_NODE: execute_boundaries}
            payload[flag] = list(dict.fromkeys(target for node in nodes for target in aliases.get(node, [node])))
    return payload


class RunManager:
    def __init__(self, runtime, registry):
        self.runtime, self.registry = runtime, registry
        self.max_active = int(os.getenv("LANGGRAPH_MAX_ACTIVE", "10"))
        self.max_queued = int(os.getenv("LANGGRAPH_MAX_QUEUED", "10"))
        if self.max_active < 1 or self.max_queued < 0:
            raise ValueError("Invalid graph execution limits")
        self.slots = asyncio.Semaphore(self.max_active)
        self.tasks = {}
        self.locks = {}
        self.logs = {}
        self.sequences = {}
        self.log_sizes = {}
        self.log_bytes = int(os.getenv("LANGGRAPH_STREAM_BUFFER_BYTES", str(8 * 1024 * 1024)))
        if self.log_bytes < 1024:
            raise ValueError("Stream buffer must be at least 1024 bytes")
        self.conditions = {}
        self.admission = asyncio.Lock()
        self.reserved = set()
        self.started = {}
        self.finalizing = set()
        self.transient_threads = set()

    async def recover(self):
        for run in self.runtime.runs.values():
            if run["status"] in {"pending", "running"}:
                run["status"] = "interrupted"
                await self.runtime.persist_run(run)
                thread = self.runtime.threads.get(run["thread_id"])
                if thread:
                    thread["status"] = "interrupted"
                    await self.runtime.persist_thread(thread)

    @staticmethod
    def snapshot_document(snapshot, tid):
        return {"values": jsonable_encoder(public_graph_values(snapshot.values)), "next": list(snapshot.next),
                "tasks": jsonable_encoder(snapshot.tasks),
                "checkpoint": (snapshot.config or {}).get("configurable", {"thread_id": tid}),
                "parent_checkpoint": (snapshot.parent_config or {}).get("configurable"),
                "metadata": jsonable_encoder(snapshot.metadata or {}),
                "created_at": snapshot.created_at,
                "interrupts": jsonable_encoder(getattr(snapshot, "interrupts", ())) }

    def graph_for_thread(self, tid):
        thread = self.runtime.require_thread(tid)
        gid = thread.get("metadata", {}).get("graph_id")
        if not gid:
            raise HTTPException(409, "Thread has no graph association")
        return self.registry.get(gid)

    async def state(self, tid, checkpoint_id=None, subgraphs=False):
        if not self.runtime.require_thread(tid).get("metadata", {}).get("graph_id"):
            return {"values": {}, "next": [], "tasks": [], "checkpoint": None, "metadata": {}, "interrupts": []}
        config = {"configurable": {"thread_id": tid}}
        if checkpoint_id:
            config["configurable"]["checkpoint_id"] = checkpoint_id
        snapshot = await self.graph_for_thread(tid).aget_state(config, subgraphs=subgraphs)
        if checkpoint_id and not snapshot.created_at:
            raise HTTPException(404, "Checkpoint not found")
        return self.snapshot_document(snapshot, tid)

    async def history(self, tid, limit=10, before=None, metadata=None):
        if not self.runtime.require_thread(tid).get("metadata", {}).get("graph_id"):
            return []
        config = {"configurable": {"thread_id": tid}}
        before_config = {"configurable": {"thread_id": tid, "checkpoint_id": before}} if before else None
        return [self.snapshot_document(s, tid) async for s in self.graph_for_thread(tid).aget_state_history(
            config, filter=metadata, before=before_config, limit=limit)]

    def graph_for_canvas_draft(self, tid):
        graph_id = self.runtime.require_thread(tid).get("metadata", {}).get("graph_id")
        if not same_graph(graph_id, RESEARCH_CANVAS_GRAPH_ID):
            raise HTTPException(404, "Research Canvas thread not found")
        return self.graph_for_thread(tid)

    @staticmethod
    async def _canvas_checkpoint(graph, tid, expected_revision):
        snapshot = await graph.aget_state({"configurable": {"thread_id": tid}})
        revision = snapshot.values.get("canvasRevision", 0)
        if expected_revision is not None and revision != expected_revision:
            raise HTTPException(409, {
                "code": "canvas_revision_conflict",
                "revision": revision,
                "message": "Research Canvas draft has changed",
            })
        return snapshot.values, revision

    @classmethod
    async def read_canvas_draft(cls, graph, tid, expected_revision=None):
        values, revision = await cls._canvas_checkpoint(graph, tid, expected_revision)
        return draft_response(values), revision

    @asynccontextmanager
    async def _state_control(self, tid):
        async with self.admission:
            await self.runtime.ensure_thread(tid)
            if any(
                r["thread_id"] == tid
                and (r["status"] in {"pending", "running"} or r["run_id"] in self.tasks)
                for r in self.runtime.runs.values()
            ):
                raise HTTPException(409, "Cannot update state during active execution")
            yield None

    async def _persist_state_projection(self, tid, snapshot, _conn):
        from server.runs.runtime import utc_now

        thread = self.runtime.threads[tid]
        now = utc_now()
        thread.update(values=jsonable_encoder(public_graph_values(snapshot.values)), state_updated_at=now, updated_at=now)
        await self.runtime.persist_thread(thread)
        self.runtime.emit(tid, "values", thread["values"], groups={"state_update"})

    async def _write_state(self, graph, tid, values, as_node, checkpoint, conn):
        config = {"configurable": {**(checkpoint or {}), "thread_id": tid}}
        updated = await graph.aupdate_state(config, values, as_node=as_node)
        snapshot = await graph.aget_state(updated)
        await self._persist_state_projection(tid, snapshot, conn)
        return snapshot

    async def write_canvas_draft(self, tid, expected_revision, document):
        async with self._state_control(tid) as conn:
            graph = self.graph_for_canvas_draft(tid)
            current, _ = await self._canvas_checkpoint(graph, tid, expected_revision)
            revision = expected_revision + 1
            canvas = {key: value for key, value in document.items() if key != "conversation"}
            changes = {"canvasDocument": canvas, "canvasRevision": revision}
            conversation = document["conversation"]
            if "conversation" in (current.get("canvasDocument") or {}) or conversation != project_conversation(current):
                changes.update(conversation_channels(conversation, replace=True))
            if current.get("result") is not None:
                changes["result"] = None
            snapshot = await self._write_state(graph, tid, changes, RESEARCH_CANVAS_COMMIT_NODE, None, conn)
        return {"document": draft_response(snapshot.values), "revision": revision}

    async def update_state(self, tid, values, as_node=None, checkpoint=None):
        async with self._state_control(tid) as conn:
            graph_id = self.runtime.require_thread(tid).get("metadata", {}).get("graph_id")
            if same_graph(graph_id, RESEARCH_CANVAS_GRAPH_ID) and (
                checkpoint
                or not isinstance(values, dict)
                or DRAFT_CHANNELS & values.keys()
            ):
                raise HTTPException(422, "Research Canvas drafts require the draft API")
            snapshot = await self._write_state(
                self.graph_for_thread(tid), tid, values, as_node, checkpoint, conn,
            )
        return self.snapshot_document(snapshot, tid)

    async def copy_thread(self, tid):
        from uuid import uuid4

        async with self._state_control(tid):
            source = self.runtime.require_thread(tid)
            target_id = str(uuid4())
            saver = self.registry.checkpointer
            source_config = {"configurable": {"thread_id": tid}}
            # Finish the read before opening writes, even with a one-connection pool.
            checkpoints = [item async for item in saver.alist(source_config)]
            try:
                for item in reversed(checkpoints):
                    config = {**item.config["configurable"], "thread_id": target_id}
                    parent = {key: value for key, value in config.items() if key != "checkpoint_id"}
                    if item.parent_config:
                        parent["checkpoint_id"] = item.parent_config["configurable"]["checkpoint_id"]
                    metadata = dict(item.metadata)
                    if "thread_id" in metadata:
                        metadata["thread_id"] = target_id
                    await saver.aput(
                        {"configurable": parent}, item.checkpoint, metadata,
                        item.checkpoint["channel_versions"],
                    )
                    writes_by_task = defaultdict(list)
                    for task_id, channel, value in item.pending_writes or ():
                        writes_by_task[task_id].append((channel, value))
                    for task_id, writes in writes_by_task.items():
                        await saver.aput_writes({"configurable": config}, writes, task_id)
                target = self.runtime.create_thread({
                    "thread_id": target_id, "metadata": source["metadata"],
                })
                target["values"] = deepcopy(source["values"])
                await self.runtime.persist_thread(target)
            except (Exception, asyncio.CancelledError):
                self.runtime.threads.pop(target_id, None)
                self.runtime.states.pop(target_id, None)
                await saver.adelete_thread(target_id)
                raise
        return target

    async def prune_thread(self, tid):
        async with self._state_control(tid):
            if not self.runtime.require_thread(tid)["metadata"].get("graph_id"):
                return
            graph = self.graph_for_thread(tid)
            graphs = [graph, *(nested for _, nested in graph.get_subgraphs(recurse=True))]
            if any(isinstance(channel, DeltaChannel) for compiled in graphs for channel in compiled.channels.values()):
                raise HTTPException(501, "Cannot prune history required by delta channels")
            saver = self.registry.checkpointer
            if isinstance(saver, InMemorySaver):
                keep_latest_in_memory(saver, tid)
            else:
                await saver.keep_latest(tid)

    async def _delete_thread_data(self, tid, *, streaming_run=None):
        await self.registry.checkpointer.adelete_thread(tid)
        if self.runtime.run_repository is not None:
            await self.runtime.run_repository.delete_for_thread(tid)
        if self.runtime.thread_repository is not None:
            await self.runtime.thread_repository.delete(tid)
        self.runtime.threads.pop(tid, None)
        self.runtime.states.pop(tid, None)
        self.runtime.close_thread_events(tid)
        self.locks.pop(tid, None)
        self.transient_threads.discard(tid)
        for run_id, run in list(self.runtime.runs.items()):
            if run["thread_id"] == tid:
                self.runtime.runs.pop(run_id)
                self.runtime.run_results.pop(run_id, None)
                if run_id != streaming_run:
                    self.expire_log(run_id)

    async def delete_thread(self, tid, automatic=False) -> bool:
        async with self._state_control(tid):
            await self._delete_thread_data(tid)
        return True

    async def create(self, thread_id, payload, wait=False):
        from uuid import uuid4

        from server.runs.runtime import utc_now
        graph, graph_id, assistant = await self.registry.resolve(str(payload["assistant_id"]))
        payload = prepare_canvas_run(graph_id, payload, assistant.config if assistant else None)
        modes = payload.get("stream_mode", ["values"])
        modes = [modes] if isinstance(modes, str) else modes
        if not isinstance(modes, list) or set(modes) - {"values", "updates", "messages", "messages-tuple", "custom", "debug", "checkpoints", "tasks"}:
            raise HTTPException(422, "Unsupported stream_mode")
        strategy = payload.get("multitask_strategy", "enqueue")
        if strategy not in {"enqueue", "reject"}:
            raise HTTPException(422, "Only enqueue/reject multitask strategies are supported")
        if payload.get("command") is not None:
            raise HTTPException(422, "Resume commands are outside phase 1")
        transient = thread_id is None and payload.get("on_completion", "delete") == "delete"
        async with self.admission:
            thread = None
            if thread_id is not None:
                if thread_id in self.transient_threads:
                    raise HTTPException(409, "Stateless run owns the temporary thread")
                try:
                    thread = await self.runtime.ensure_thread(thread_id)
                except HTTPException as error:
                    if error.status_code != 404 or payload.get("if_not_exists") != "create":
                        raise
            bound_graph = thread.get("metadata", {}).get("graph_id") if thread else None
            if bound_graph and not same_graph(bound_graph, graph_id):
                raise HTTPException(409, "Thread belongs to another graph")
            live = [r for r in self.runtime.runs.values() if r["status"] in {"pending", "running"}]
            same_thread = any(r["thread_id"] == thread_id for r in live)
            if strategy == "reject" and same_thread:
                raise HTTPException(409, "Thread already has an active run")
            immediate = len(self.reserved) < self.max_active and not same_thread
            queued_count = sum(r["run_id"] not in self.reserved for r in live)
            if not immediate and queued_count >= self.max_queued:
                raise HTTPException(429, "Run capacity exceeded", headers={"Retry-After": "1"})
            if thread is None:
                thread = await self.runtime.create_thread_persisted(
                    {"thread_id": thread_id, "metadata": {"graph_id": graph_id}}
                )
                thread_id = thread["thread_id"]
            if transient:
                self.transient_threads.add(thread_id)
            now = utc_now()
            run = {"run_id": str(uuid4()), "thread_id": thread_id,
                   "assistant_id": str(payload["assistant_id"]), "created_at": now,
                   "updated_at": now, "status": "pending", "metadata": deepcopy(payload.get("metadata") or {}),
                   "kwargs": deepcopy(payload), "multitask_strategy": strategy}
            self.runtime.runs[run["run_id"]] = run
            if immediate:
                self.reserved.add(run["run_id"])
            self.logs[run["run_id"]] = deque()
            self.sequences[run["run_id"]] = 0
            self.log_sizes[run["run_id"]] = 0
            self.conditions[run["run_id"]] = asyncio.Condition()
            thread = self.runtime.threads[thread_id]
            thread["metadata"].setdefault("graph_id", graph_id)
            thread["status"] = "busy"
            await self.runtime.persist_run(run)
            await self.runtime.persist_thread(thread)
            await self.publish(run, "metadata", {"run_id": run["run_id"]}, thread_event=False)
            self.started[run["run_id"]] = asyncio.Event()
            task = asyncio.create_task(self.execute(run, graph, graph_id, assistant, wait))
            self.tasks[run["run_id"]] = task
        if wait:
            _, result = await asyncio.shield(task)
            return run, canvas_run_response(result)
        return run, None

    async def publish(self, run, kind, data, *, thread_event=True):
        rid = run["run_id"]
        log = self.logs[rid]
        encoded = jsonable_encoder(data)
        size = len(json.dumps(encoded, ensure_ascii=False).encode())
        self.sequences[rid] += 1
        log.append((self.sequences[rid], kind, encoded, size))
        self.log_sizes[rid] += size
        while len(log) > 1 and (len(log) > 256 or self.log_sizes[rid] > self.log_bytes):
            self.log_sizes[rid] -= log.popleft()[3]
        async with self.conditions[rid]:
            self.conditions[rid].notify_all()
        if not thread_event:
            return
        method, *namespace = kind.split("|")
        groups = {"run_modes"}
        if method in {"metadata", "end"}:
            groups.add("lifecycle")
            encoded = {**encoded, "run_id": rid}
        self.runtime.emit(run["thread_id"], method, encoded, groups=groups, namespace=namespace)

    async def execute(self, run, graph, graph_id, assistant, wait=False):
        from server.runs.runtime import utc_now
        payload, tid = run["kwargs"], run["thread_id"]
        self.started[run["run_id"]].set()
        lock = self.locks.setdefault(tid, asyncio.Lock())
        try:
            await lock.acquire()
        except asyncio.CancelledError:
            run["status"] = "interrupted"
            return run, await self._finalize(run, None, None)

        projection = error_event = None
        try:
            async with self.slots:
                self.reserved.add(run["run_id"])
                run["status"] = "running"
                await self.runtime.persist_run(run)
                self.runtime.emit(tid, "metadata", {"run_id": run["run_id"]}, groups={"run_modes", "lifecycle"})
                config = deepcopy(assistant.config if assistant else {})
                incoming = payload.get("config") or {}
                config = {**config, **incoming, "configurable": {**config.get("configurable", {}), **incoming.get("configurable", {}), "thread_id": tid}, "metadata": {**config.get("metadata", {}), **incoming.get("metadata", {}), "run_id": run["run_id"], "graph_id": graph_id}}
                context = {**(assistant.context if assistant else {}), **(payload.get("context") or {})}
                modes = payload.get("stream_mode", ["values"])
                modes = [modes] if isinstance(modes, str) else modes
                requested = ["messages" if m == "messages-tuple" else m for m in modes]
                # Always consume values to persist thread's latest searchable projection.
                requested = list(dict.fromkeys([*requested, "values"]))
                nested = bool(payload.get("stream_subgraphs", False))
                is_canvas_run = same_graph(graph_id, RESEARCH_CANVAS_GRAPH_ID)
                canvas_compatibility = is_canvas_run and (wait or "values" in modes)
                with capture_canvas_result(canvas_compatibility) as canvas_results:
                    async for chunk in graph.astream(payload.get("input"), config=config,
                            context=context, stream_mode=requested, subgraphs=nested,
                            interrupt_before=payload.get("interrupt_before"), interrupt_after=payload.get("interrupt_after")):
                        namespace, kind, data = chunk if nested else ((), *chunk)
                        if kind == "values" and not namespace:
                            data = with_canvas_result(public_graph_values(data), canvas_results)
                            self.runtime.run_results[run["run_id"]] = jsonable_encoder(data)
                            data = canvas_run_response(data)
                        if is_canvas_run and kind in {"updates", "debug", "tasks", "checkpoints"} and not namespace:
                            data = public_graph_diagnostics(data)
                        if kind in requested and (kind != "values" or "values" in modes):
                            name = "messages-tuple" if kind == "messages" else kind
                            if namespace:
                                name += "|" + "|".join(namespace)
                            await self.publish(run, name, data)
                snapshot = await graph.aget_state(config)
                output = jsonable_encoder(public_graph_values(snapshot.values))
                self.runtime.run_results[run["run_id"]] = with_canvas_result(output, canvas_results)
                thread = self.runtime.threads[tid]
                thread.update(values=output, state_updated_at=utc_now(), updated_at=utc_now())
                run["status"] = "interrupted" if snapshot.next else "success"
                projection = output
        except asyncio.CancelledError:
            run["status"] = "interrupted"
        except Exception as error:  # noqa: BLE001 - execution errors become run events
            run["status"] = "error"
            run["metadata"]["error"] = str(error)
            error_event = {"error": type(error).__name__, "message": str(error)}
        finally:
            try:
                result = await self._finalize(run, projection, error_event)
            finally:
                lock.release()
        return run, result

    async def _finalize(self, run, projection, error_event):
        from server.runs.runtime import utc_now

        rid, tid = run["run_id"], run["thread_id"]
        self.finalizing.add(rid)
        self.reserved.discard(rid)
        result = self.runtime.run_results.get(rid)
        transient = tid in self.transient_threads
        try:
            if error_event:
                await self.publish(run, "error", error_event)
            run["updated_at"] = utc_now()
            thread = self.runtime.threads.get(tid)
            if thread:
                others = any(r["run_id"] != run["run_id"] and r["thread_id"] == tid and r["status"] in {"pending", "running"} for r in self.runtime.runs.values())
                thread["status"] = "busy" if others else ("idle" if run["status"] == "success" else run["status"])
                await self.runtime.persist_thread(thread)
            if projection is not None:
                self.runtime.emit(tid, "values", projection, groups={"state_update"})
            await self.runtime.persist_run(run, result)
        finally:
            try:
                if transient:
                    async with self.admission:
                        await self._delete_thread_data(tid, streaming_run=rid)
            finally:
                try:
                    await self.publish(run, "end", {}, thread_event=not transient)
                finally:
                    self.tasks.pop(rid, None)
                    self.started.pop(rid, None)
                    self.finalizing.discard(rid)
                    if transient:
                        self.expire_log(rid)
                    else:
                        asyncio.get_running_loop().call_later(60, self.expire_log, rid)
        return result

    def expire_log(self, rid):
        self.logs.pop(rid, None)
        self.conditions.pop(rid, None)
        self.sequences.pop(rid, None)
        self.log_sizes.pop(rid, None)

    async def join(self, rid) -> object | None:
        task = self.tasks.get(rid)
        if task:
            await asyncio.shield(task)

    async def cancel(self, run):
        rid = run["run_id"]
        task = self.tasks.get(rid)
        if task is None:
            return self.runtime.runs.get(rid, run)
        # Let execute enter its cancellation handler before delivering cancel.
        await self.started[rid].wait()
        if rid not in self.finalizing and not task.cancelling() and not task.done():
            task.cancel()
        completed, _ = await asyncio.shield(task)
        return completed

    def stream(self, run, cursor=0):
        rid = run["run_id"]
        return self._stream(run, cursor, self.logs.get(rid), self.conditions.get(rid))

    async def _stream(self, run, cursor, log, condition):
        rid = run["run_id"]
        if log is None and not cursor:
            yield "event: metadata\ndata: " + json.dumps({"run_id": rid}) + "\n\n"
            yield "event: values\ndata: " + json.dumps(canvas_run_response(self.runtime.run_results.get(rid))) + "\n\n"
            yield "event: end\ndata: {}\n\n"
            return
        gap = 'event: error\ndata: {"error":"stream_buffer_gap","message":"Fetch thread state to recover latest values"}\n\n'
        if log is None:
            yield gap
            yield "event: end\ndata: {}\n\n"
            return
        index = cursor
        while True:
            async with condition:
                await condition.wait_for(lambda after=index: bool(log) and (log[-1][0] > after or log[-1][1] == "end"))
                batch = [item for item in log if item[0] > index]
            if not batch:
                return
            if batch[0][0] > index + 1:
                if not index:
                    yield "event: metadata\ndata: " + json.dumps({"run_id": rid}) + "\n\n"
                yield gap
                yield "event: end\ndata: {}\n\n"
                return
            for sequence, kind, data, _size in batch:
                index = sequence
                yield f"id: {index}\nevent: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
                if kind == "end":
                    return

    async def close(self):
        await asyncio.gather(*(self.cancel(self.runtime.runs[rid]) for rid in list(self.tasks)), return_exceptions=True)
        self.runtime.close_thread_streams()
