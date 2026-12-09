"""Run matched SEC stages against a disposable Neo4j container and record metrics."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import resource
import shutil
import sqlite3
import statistics
import subprocess
import sys
import time
import uuid
from contextlib import nullcontext
from pathlib import Path

from benchmark_sec_model2_phases import PhaseSpans, model2_phase_spans, phase_timings

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE / "src"))
SCOPE = "sec-full"


def docker(*arguments):
    return subprocess.check_output(
        ["docker", *arguments], text=True, timeout=15
    ).strip()


def directory_bytes(path):
    return sum(entry.stat().st_size for entry in path.rglob("*") if entry.is_file())


def graph_disk(container):
    output = docker(
        "exec", container, "du", "-sk", "/data/databases", "/data/transactions"
    )
    return {
        path.rsplit("/", 1)[-1]: int(kib) * 1024
        for kib, path in (line.split() for line in output.splitlines())
    }


def graph_memory(container):
    usage = docker("stats", "--no-stream", "--format", "{{.MemUsage}}", container)
    memory = re.fullmatch(r"([0-9.]+)\s*([KMGT]?i?B)", usage.split("/")[0].strip())
    if not memory:
        raise ValueError("Unknown Neo4j Docker memory unit")
    units = {
        "B": 1,
        **{f"{unit}iB": 1024**i for i, unit in enumerate("KMGT", 1)},
        **{f"{unit}B": 1000**i for i, unit in enumerate("KMGT", 1)},
    }
    return round(float(memory[1]) * units[memory[2]])


def worker_cache_bytes(work):
    return sum(directory_bytes(work / name) for name in ("cache", ".tmp", "xdg"))


async def model(stage, source, result):
    os.environ["XDG_CONFIG_HOME"] = str(result.parent / "xdg")
    cache_before = worker_cache_bytes(result.parent)
    from domains.sec_modeling import runtime
    from domains.sec_modeling.chunking import MODEL2_CHUNKER_VERSION
    from domains.sec_modeling.classification import SCORING_VERSION
    from domains.sec_modeling.contracts import ModelingRequest
    from domains.sec_modeling.store import GraphStore

    filing = json.loads(source.read_text())
    source_html = filing["sourceHtml"]
    source_hash = hashlib.sha256(source_html.encode()).hexdigest()
    if filing["checksum"] != source_hash:
        raise ValueError("Source checksum mismatch")
    request = ModelingRequest(
        runId=uuid.uuid4().hex,
        executionToken=uuid.uuid4().hex,
        cik=filing["cik"],
        accessionNo=filing["accessionNo"],
        sourceHtml=source_html if stage != 2 else None,
        sourceHash=source_hash,
        metadata={
            key: filing[key]
            for key in ("ticker", "formType", "filingDate", "reportDate", "sourceUrl")
        }
        | {"companyName": filing["name"]},
    )
    if stage == 2:
        from domains.sec_modeling.model2_policy import (
            UNRESOLVED_FACT_POLICY,
            model2_preserves_unresolved_statements,
        )
        from domains.sec_modeling.model2_topics import TOPIC_REFUSAL_RECOVERY_VERSION

        graph = GraphStore()
        try:
            active = graph.active(request.filing_id, 1)
        finally:
            graph.close()
        if not active or active.get("sourceHash") != source_hash:
            raise ValueError("Matching model 1 generation is required")
        request.inputGenerationId = active["id"]

    queue = asyncio.Queue()
    spans = PhaseSpans(result.with_suffix(".phases.jsonl"))
    with model2_phase_spans(spans) if stage == 2 else nullcontext():
        started = time.monotonic()
        await runtime.execute(stage, request, queue)
        duration = round(time.monotonic() - started, 3)
    item_seconds = []
    terminal = {}
    current_item = None
    unresolved_fact_alignment = None
    while (event := await queue.get()) is not None:
        if "benchmarkUnresolvedFactAlignment" in event:
            unresolved_fact_alignment = event["benchmarkUnresolvedFactAlignment"]
        if event.get("benchmarkItem"):
            current_item = event["benchmarkItem"]
        if event.get("benchmarkPhase"):
            spans.append(
                (
                    event["benchmarkPhase"],
                    event["benchmarkStartedNs"],
                    event["benchmarkFinishedNs"],
                )
            )
        if event["type"] in {"completed", "error"}:
            terminal = event
        match = re.fullmatch(
            r"Item ([^ ]+) extracted in ([\d.]+)s", event.get("message", "")
        )
        if match:
            item_seconds.append({"item": match[1], "seconds": float(match[2])})
    usage = resource.getrusage(resource.RUSAGE_SELF)
    rss = usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
    report = {
        "runId": request.runId,
        "status": "published" if terminal.get("type") == "completed" else "failed",
        "durationSeconds": duration,
        "workerPeakRssBytes": rss,
        "neo4jConnectionChecks": {"idleSeconds": 15, "maxLifetimeSeconds": 120},
        "sourceChecksum": source_hash,
        "ticker": filing["ticker"],
        **({"classificationProfile": SCORING_VERSION} if stage in (2, 3) else {}),
        **(
            {
                "topicWorkers": int(os.environ.get("SEC_BENCHMARK_TOPIC_WORKERS", "1")),
                "chunkerVersion": MODEL2_CHUNKER_VERSION,
                "topicRefusalRecovery": TOPIC_REFUSAL_RECOVERY_VERSION,
                "unresolvedFactPolicy": (
                    UNRESOLVED_FACT_POLICY
                    if model2_preserves_unresolved_statements()
                    else "strict"
                ),
                "unresolvedFactAlignment": unresolved_fact_alignment,
            }
            if stage == 2
            else {}
        ),
        "counts": terminal.get("counts", {}),
        "itemPipelineSeconds": item_seconds,
        **({"model2Substages": phase_timings(spans)} if stage == 2 else {}),
        "workerCacheBytesWritten": worker_cache_bytes(result.parent) - cache_before,
    }
    if report["status"] == "failed":
        from neo4j.exceptions import DriverError, Neo4jError

        if terminal.get("benchmarkFailureLocation"):
            report["failureLocation"] = terminal["benchmarkFailureLocation"]
        if current_item is not None:
            report["lastStartedItem"] = current_item

        message = terminal.get("message", "")
        error_type = re.fullmatch(r"Modeling failed: ([A-Za-z]+)", message)
        graph = GraphStore()
        try:
            error_code = graph.run_state(request.runId).get("errorCode")
        except (DriverError, Neo4jError):
            error_code = None
        finally:
            graph.close()
        report["errorCategory"] = error_code or (
            error_type[1] if error_type else terminal.get("code", "no-terminal-event")
        )
        safe_messages = {
            "Unexpected OAuth model or incomplete response",
            "SEC OAuth structured response missing or refused",
            "Invalid SEC OAuth structured response",
            "SEC OAuth classifier must answer each question",
            "Invalid or duplicate SEC OAuth score row",
            "Malformed SEC OAuth score distribution",
            "Invalid ordinal SEC OAuth score",
            "Required SEC OAuth topic choice was refused",
            "Topic refusal retry returned the wrong proposition",
            "Extractor returned no-evidence metatext for a substantive chunk",
            "Missing Chunk topic Decisions evidence",
            "Missing Chunk topic Decisions evidence for support reconciliation",
            "Missing Item to Source binding",
            "Statements without supporting chunks",
            "Missing Chunk/Statement embeddings",
            "Expected proposition Statement/Topic/Chunk nodes do not match existing graph",
            "Extracted statements must preserve every proposition exactly once",
            "Cannot reconstruct proposition unambiguously",
            "Cannot reconstruct missing or duplicate proposition content",
            "Cannot reconstruct missing proposition content",
            "Topic decision must be an allowed choice",
            "Topic decision requires eight probabilities",
            "Every proposition needs one topic decision",
            "Topic distribution coverage mismatch",
            "Arelle could not load Inline XBRL facts",
            "XBRL context entity does not match requested CIK",
        }
        if message in safe_messages:
            report["errorDetail"] = message
        elif message.startswith(
            ("Incomplete lexical coverage:", "Lexical graph incomplete:")
        ):
            report["errorDetail"] = message.split(":", 1)[0]
    result.write_text(json.dumps(report))


def provider_usage(ledger_path, scope):
    if not ledger_path.exists():
        return {}
    with sqlite3.connect(ledger_path) as connection:
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(provider_attempts)")
        }
        if not columns:
            return {}
        elapsed = "elapsed_ms" if "elapsed_ms" in columns else "NULL"
        rows = connection.execute(
            f"SELECT purpose, model, status, usage_json, reserved_tokens, {elapsed} "
            "FROM provider_attempts WHERE scope=? ORDER BY id",
            (scope,),
        ).fetchall()
    usage_by_provider = {}
    for purpose, name, status, usage, reserved, millis in rows:
        group = usage_by_provider.setdefault(
            purpose,
            {
                "attempts": 0,
                "responses2xx": 0,
                "statusCounts": {},
                "usage": {},
                "embeddingTokensWithReservations": 0,
                "responseLatencySecondsSum": 0,
                "responseLatencyMeasuredCalls": 0,
                "models": [],
            },
        )
        group["attempts"] += 1
        group["responses2xx"] += int(status is not None and 200 <= status < 300)
        label = str(status) if status is not None else "no-response"
        group["statusCounts"][label] = group["statusCounts"].get(label, 0) + 1
        if name not in group["models"]:
            group["models"].append(name)
        for key, value in json.loads(usage or "{}").items():
            if type(value) is int:
                group["usage"][key] = group["usage"].get(key, 0) + value
        if purpose == "embedding":
            group["embeddingTokensWithReservations"] += reserved
        if millis is not None:
            group["responseLatencySecondsSum"] += millis / 1000
            group["responseLatencyMeasuredCalls"] += 1
    if embedding := usage_by_provider.get("embedding"):
        from domains.sec_modeling.benchmark_usage import EMBEDDING_USD_PER_MILLION

        embedding["estimatedUsdIncludingReservations"] = (
            embedding["embeddingTokensWithReservations"]
            * EMBEDDING_USD_PER_MILLION
            / 1_000_000
        )
    return usage_by_provider


def run_stage(args, accession, stage, attempt):
    scope = f"{SCOPE}:{args.session}:{accession}:M{stage}:{attempt}"
    work = args.output.parent / (args.output.stem + "-worker")
    work.mkdir(exist_ok=True, mode=0o700)
    result = work / f"{accession}-M{stage}-{attempt}.json"
    cache_before = worker_cache_bytes(work)
    disk_before = graph_disk(args.container)
    graph_peak = graph_memory(args.container)
    env = os.environ | {"SEC_BENCHMARK_SCOPE": scope}
    source = args.source / f"{accession}.json"
    log_path = work / f"{accession}-M{stage}-{attempt}.log"
    with log_path.open("w") as log:
        child = subprocess.Popen(
            [sys.executable, __file__, "worker", str(stage), str(source), str(result)],
            cwd=work,
            env=env,
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
        try:
            while child.poll() is None:
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    graph_peak = max(graph_peak, graph_memory(args.container))
        finally:
            if child.poll() is None:
                os.killpg(child.pid, 15)
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, 9)
                    child.wait()
    graph_peak = max(graph_peak, graph_memory(args.container))
    disk_after = graph_disk(args.container)
    measured = (
        json.loads(result.read_text())
        if result.exists()
        else {"status": "worker-failed"}
    )
    providers = provider_usage(args.usage / "usage.sqlite3", scope)
    for phase, purpose in {
        "statements": "statement-extraction",
        "entitiesAndValidation": "entity-fact-extraction",
        "topicScoring": "model2-topic",
        "embeddingAndIndex": "embedding",
    }.items():
        if phase in measured.get("model2Substages", {}) and purpose in providers:
            measured["model2Substages"][phase]["provider"] = providers[purpose]
    if (
        "entitiesAndValidation" in measured.get("model2Substages", {})
        and "entity-fact-repair" in providers
    ):
        measured["model2Substages"]["entitiesAndValidation"]["repairProvider"] = (
            providers["entity-fact-repair"]
        )
    log_lines = log_path.read_text(errors="replace").splitlines()
    return {
        "accession": accession,
        "stage": stage,
        "attempt": attempt,
        **measured,
        "workerExitCode": child.returncode,
        "neo4jSampledPeakBytes": graph_peak,
        "neo4jDiskBeforeBytes": disk_before,
        "neo4jDiskAfterBytes": disk_after,
        "neo4jDiskDeltaBytes": {
            key: disk_after[key] - disk_before[key] for key in disk_before
        },
        "workerCacheDeltaBytes": measured.get(
            "workerCacheBytesWritten", worker_cache_bytes(work) - cache_before
        ),
        "providers": providers,
        "topicRefusalRetries": sum(
            "SEC OAuth topic refusal retry" in line for line in log_lines
        ),
        "classificationSplitRetries": sum(
            "SEC OAuth split retry for" in line for line in log_lines
        ),
    }


def describe(values):
    return {"min": min(values), "max": max(values), "mean": statistics.mean(values)}


def aggregate(results):
    totals = {}
    for stage in (1, 2, 3):
        attempted = [row for row in results if row["stage"] == stage]
        published = [row for row in attempted if row["status"] == "published"]
        if not attempted:
            continue
        summary = {
            "publishedRuns": len(published),
            "failedAttempts": sum(
                row["status"] in {"failed", "worker-failed"} for row in attempted
            ),
            "blockedRuns": sum(row["status"] == "blocked-model-1" for row in attempted),
            "benchmarkRetries": sum(row.get("attempt", 1) > 1 for row in attempted),
        }
        if published:
            summary.update(
                {
                    field: describe([row[field] for row in published])
                    for field in (
                        "durationSeconds",
                        "workerPeakRssBytes",
                        "neo4jSampledPeakBytes",
                        "workerCacheDeltaBytes",
                    )
                }
            )
            summary["neo4jDiskDeltaBytes"] = {
                field: describe(
                    [row["neo4jDiskDeltaBytes"][field] for row in published]
                )
                for field in ("databases", "transactions")
            }
        if stage == 2:
            failed = [
                row for row in attempted if row["status"] in {"failed", "worker-failed"}
            ]
            for group, rows in (
                ("model2Substages", published),
                ("failedModel2Substages", failed),
            ):
                for phase in phase_timings([]):
                    values = [
                        measured["elapsedSeconds"]
                        for row in rows
                        if (measured := row.get("model2Substages", {}).get(phase))
                        and measured["elapsedSeconds"] is not None
                    ]
                    if values:
                        summary.setdefault(group, {})[phase] = describe(values) | {
                            "measuredRuns": len(values),
                        }
        for purpose in sorted(
            {purpose for row in attempted for purpose in row.get("providers", {})}
        ):
            measured = [
                row["providers"][purpose]
                for row in attempted
                if purpose in row.get("providers", {})
            ]
            summary.setdefault("providerAttempts", {})[purpose] = {
                "count": sum(row["attempts"] for row in measured),
                "non2xxOrUnconfirmed": sum(
                    row["attempts"] - row["responses2xx"] for row in measured
                ),
                "latencySecondsSum": round(
                    sum(row["responseLatencySecondsSum"] for row in measured), 3
                ),
                "elapsedMeasured": sum(
                    row["responseLatencyMeasuredCalls"] for row in measured
                ),
            }
        totals[f"M{stage}"] = summary
    return totals


def audit(args):
    if not args.container.startswith("sec-lexical-baseline-"):
        raise ValueError("Pass an owned, disposable sec-lexical-baseline-* container")
    neo4j_address = docker("port", args.container, "7687/tcp")
    if not re.fullmatch(r"127\.0\.0\.1:[0-9]+", neo4j_address):
        raise ValueError("Docker Neo4j requires a single loopback port")
    if args.output.exists():
        raise ValueError("Use a new output path for each execution")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if len(args.accession) != len(set(args.accession)) or any(
        not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", accession)
        for accession in args.accession
    ):
        raise ValueError("Supply unique SEC accession numbers")
    if args.taxonomy_cache:
        config = args.output.parent / (args.output.stem + "-worker") / "xdg"
        # Arelle puts cache directly in userAppDir on macOS and in its cache child on Linux.
        target = config / ("arelle" if sys.platform == "darwin" else "arelle/cache")
        target.mkdir(parents=True, mode=0o700)
        for scheme in ("http", "https"):
            source = args.taxonomy_cache / scheme
            if source.is_dir():
                shutil.copytree(source, target / scheme)
    args.session = uuid.uuid4().hex
    os.environ.update(
        {
            "NEO4J_URI": "bolt://" + neo4j_address,
            "NEO4J_USER": "neo4j",
            "NEO4J_DATABASE": "neo4j",
            "ENV_PROFILE": "local",
            "SEC_BENCHMARK_USAGE_DIR": str(args.usage),
            "SEC_CLASSIFICATION_PROVIDER": "oauth-responses",
            "SEC_CLASSIFICATION_MODEL": "gpt-6-luna",
            "SEC_BENCHMARK_TOPIC_WORKERS": str(args.topic_workers),
            "SEC_BENCHMARK_PRESERVE_UNRESOLVED": "1"
            if args.preserve_unresolved_statements
            else "0",
        }
    )
    from domains.sec_modeling.benchmark_usage import benchmark_preflight

    benchmark_preflight()
    results = []
    completed_model1 = set()
    report = {
        "providers": {"generation": "local OAuth proxy", "embedding": "direct OpenAI"},
        "results": results,
    }
    temporary = args.output.with_suffix(".partial")
    for stage in args.stage:
        for accession in args.accession:
            if stage == 2 and 1 in args.stage and accession not in completed_model1:
                results.append(
                    {
                        "accession": accession,
                        "stage": stage,
                        "status": "blocked-model-1",
                    }
                )
            else:
                for attempt in range(1, args.attempts + 1):
                    row = run_stage(args, accession, stage, attempt)
                    results.append(row)
                    if row["status"] == "published":
                        if stage == 1:
                            completed_model1.add(accession)
                        break
            report["publishedStageStatistics"] = aggregate(results)
            temporary.write_text(json.dumps(report, indent=2) + "\n")
            temporary.replace(args.output)
            print(accession, stage, results[-1]["status"], flush=True)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "worker":
        from functools import partial
        from unittest.mock import patch

        from neo4j import GraphDatabase

        stage, source, result = sys.argv[2:]
        os.environ.setdefault("SEC_BENCHMARK_PRESERVE_UNRESOLVED", "1")
        # The benchmark uses forwarded Docker sockets. Recheck idle sockets after
        # provider calls in both the application and Toolkit clients.
        checked_driver = partial(
            GraphDatabase.driver, liveness_check_timeout=15, max_connection_lifetime=120
        )
        with patch.object(GraphDatabase, "driver", checked_driver):
            asyncio.run(model(int(stage), Path(source), Path(result)))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=lambda arg: Path(arg).resolve(), required=True)
    parser.add_argument("--usage", type=lambda arg: Path(arg).resolve(), required=True)
    parser.add_argument("--output", type=lambda arg: Path(arg).resolve(), required=True)
    parser.add_argument("--container", required=True)
    parser.add_argument(
        "--taxonomy-cache",
        type=lambda arg: Path(arg).resolve(),
        help="Read-only source to seed the disposable Arelle taxonomy cache",
    )
    parser.add_argument("--accession", nargs="+", required=True)
    parser.add_argument(
        "--stage", nargs="+", choices=(1, 2, 3), type=int, default=[1, 3, 2]
    )
    parser.add_argument("--attempts", choices=(1, 2), type=int, default=1)
    parser.add_argument("--topic-workers", choices=(1, 2, 3, 4), type=int, default=1)
    parser.add_argument(
        "--preserve-unresolved-statements",
        action=argparse.BooleanOptionalAction,
        default=True,
    )
    args = parser.parse_args()
    audit(args)


if __name__ == "__main__":
    main()
