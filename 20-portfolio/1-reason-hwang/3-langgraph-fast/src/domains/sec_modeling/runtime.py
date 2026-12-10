import asyncio
import hashlib
import json
import logging
import threading

from domains.sec_modeling.embedding import DIMENSIONS, INPUT_VERSION, MODEL
from domains.sec_modeling.store import GraphStore, RunAlreadyExecuting
from domains.tenk.document_structure import PARSER_VERSION

_tasks = {}
_cancel = {}
_lock = threading.Lock()
_logger = logging.getLogger(__name__)


def benchmark_failure_location(error):
    from pathlib import Path
    from traceback import extract_tb

    root = Path(__file__).resolve().parents[2]
    for frame in reversed(extract_tb(error.__traceback__)):
        path = Path(frame.filename).resolve()
        if path.is_relative_to(root):
            return {
                "exception": type(error).__name__,
                "file": path.relative_to(root).as_posix(),
                "function": frame.name,
                "line": frame.lineno,
            }
    return {"exception": type(error).__name__}


async def execute(stage, request, queue):
    from domains.sec_modeling.benchmark_usage import benchmark_preflight, usage_enabled
    from domains.sec_modeling.chunking import MODEL2_CHUNKER_VERSION

    store = None
    generation = hashlib.sha256(
        (request.runId + request.executionToken).encode()
    ).hexdigest()
    flag = threading.Event()
    _cancel[request.runId] = (request.executionToken, flag)
    loop = asyncio.get_running_loop()
    generation_quality = None

    def progress(**data):
        nonlocal generation_quality
        if quality := data.pop("generationQuality", None):
            generation_quality = quality
            if usage_enabled():
                data["benchmarkUnresolvedFactAlignment"] = {
                    "chunks": quality["unresolvedFactChunks"],
                    "statements": quality["unresolvedFactStatements"],
                }
        if not data:
            return
        loop.call_soon_threadsafe(
            queue.put_nowait, {"type": "progress", "runId": request.runId, **data}
        )

    try:
        store = GraphStore()

        def cancelled():
            return flag.is_set() or store.run_state(request.runId)["status"] == "CANCELLED"

        if stage != 1:
            benchmark_preflight()
        if stage == 3:
            request.extractionModel = "gpt-6-luna"
        elif stage == 2 and request.extractionModel not in {"gpt-5.6-sol", "gpt-5.6-luna"}:
            raise ValueError(
                "Model 2 requires sol or luna extraction through the OAuth proxy"
            )
        store.initialize()
        existing = store.run_state(request.runId)
        if (
            existing.get("executionToken")
            and existing["executionToken"] != request.executionToken
        ):
            raise ValueError("Run id belongs to another execution token")
        if existing["status"] == "SUCCEEDED":
            await queue.put(
                {
                    "type": "completed",
                    "runId": request.runId,
                    "generationId": existing["generationId"],
                    "counts": existing.get("counts", {}),
                }
            )
            return
        store.claim(request.runId, request.executionToken)
        if stage in (1, 3):
            if not request.sourceHtml:
                raise ValueError("sourceHtml required")
            actual = hashlib.sha256(request.sourceHtml.encode()).hexdigest()
            if request.sourceHash and request.sourceHash != actual:
                raise ValueError("sourceHash mismatch")
            request.sourceHash = actual
        from domains.sec_modeling.model3_selection import (
            selection_policy_hash,
            selection_prompt_hash,
        )

        model3_policy_hash = selection_policy_hash() + selection_prompt_hash()
        model2_policy_hash = None
        model2_build_policy_hash = None
        if stage == 2:
            from domains.sec_modeling.classification import (
                OAUTH_PROVIDER,
                classification_provider,
            )
            from domains.sec_modeling.model2_policy import (
                UNRESOLVED_FACT_POLICY,
                model2_preserves_unresolved_statements,
                runtime_policy_hash,
            )
            from domains.sec_modeling.model2_support import BUILD_POLICY_HASH
            from domains.sec_modeling.model2_topics import (
                TOPIC_REFUSAL_RECOVERY_VERSION,
            )

            model2_policy_hash = runtime_policy_hash()
            model2_oauth = classification_provider() == OAUTH_PROVIDER
            model2_build_policy_hash = BUILD_POLICY_HASH
        config_hash = hashlib.sha256(
            json.dumps(
                {
                    "stage": stage,
                    "version": "sec-modeling/3",
                    **({"parserVersion": PARSER_VERSION} if stage == 1 else {}),
                    "selectionPolicy": model3_policy_hash if stage == 3 else None,
                    **(
                        {
                            "lexicalPolicy": model2_policy_hash,
                            "lexicalBuildPolicy": model2_build_policy_hash,
                            **({"topicRefusalRecovery": TOPIC_REFUSAL_RECOVERY_VERSION} if model2_oauth else {}),
                            **({"unresolvedFactPolicy": UNRESOLVED_FACT_POLICY}
                               if model2_preserves_unresolved_statements() else {}),
                        }
                        if stage == 2
                        else {}
                    ),
                    "chunkerVersion": MODEL2_CHUNKER_VERSION if stage in (1, 2) else "sec-chunker/2",
                    "model": request.extractionModel if stage != 1 else None,
                    "embedding": f"{MODEL}/{DIMENSIONS}/{INPUT_VERSION}",
                },
                sort_keys=True,
            ).encode()
        ).hexdigest()

        def work():
            # Toolkit configuration is process-global. Serialize all modeling to avoid model cross-talk.
            with _lock:
                if flag.is_set():
                    raise InterruptedError("Execution cancelled")
                if stage == 1:
                    from domains.sec_modeling.model1 import build_document

                    return build_document(request, generation, store, progress, cancelled)
                if stage == 2:
                    from domains.sec_modeling.model2 import build_lexical

                    return build_lexical(
                        request,
                        generation,
                        store,
                        progress,
                        cancelled,
                    )
                from domains.sec_modeling.model3 import build_xbrl

                return build_xbrl(
                    request,
                    generation,
                    store,
                    progress,
                    cancelled,
                )

        counts = await asyncio.to_thread(work)
        if flag.is_set():
            raise InterruptedError("Execution cancelled")
        store.publish(
            request, stage, generation, counts, config_hash,
            **({"model2_quality": generation_quality} if generation_quality else {}),
        )
        await queue.put(
            {
                "type": "completed",
                "runId": request.runId,
                "generationId": generation,
                "counts": counts,
            }
        )
    except Exception as error:  # noqa: BLE001 - worker boundary persists all terminal failures
        status = "CANCELLED" if isinstance(error, InterruptedError) else "FAILED"
        if store is not None and not isinstance(error, RunAlreadyExecuting):
            try:
                store.finish_failed(
                    request.runId, request.executionToken, status, type(error).__name__
                )
            except Exception:  # noqa: BLE001 - still terminate stream if persistence is unavailable
                _logger.warning(
                    "Could not persist modeling failure; reconciliation required"
                )
        # Do not forward provider errors (may include endpoints, headers, credentials).
        message = (
            str(error)
            if isinstance(error, (ValueError, InterruptedError))
            else f"Modeling failed: {type(error).__name__}"
        )
        await queue.put(
            {
                "type": "error",
                "runId": request.runId,
                "code": status,
                "message": message,
                **({"benchmarkFailureLocation": benchmark_failure_location(error)} if usage_enabled() else {}),
            }
        )
    finally:
        try:
            if store is not None:
                store.close()
        except Exception as error:  # noqa: BLE001 - cleanup cannot change the terminal outcome
            _logger.warning("Could not close modeling graph: %s", type(error).__name__)
        finally:
            _cancel.pop(request.runId, None)
            queue.put_nowait(None)


def launch(stage, request):
    if request.runId in _tasks and not _tasks[request.runId].done():
        raise ValueError("Run already executing")
    queue = asyncio.Queue()
    task = asyncio.create_task(execute(stage, request, queue))
    _tasks[request.runId] = task
    task.add_done_callback(lambda completed: _tasks.pop(request.runId, None))
    return queue


def cancel(run_id, token):
    pair = _cancel.get(run_id)
    graph = GraphStore()
    try:
        graph.cancel(run_id, token)
    finally:
        graph.close()
    if pair:
        if pair[0] != token:
            raise ValueError("Execution token mismatch")
        pair[1].set()
