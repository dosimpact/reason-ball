"""One-off real-model OpenUI comparison. Run from the workspace root as documented."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import random
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage

from graph.primary_graphs.research_canvas_agent.node.openui.program import render, scoped_patch, statements
from graph.primary_graphs.research_canvas_agent.prompts.turn import EDIT_PROMPT
from graph.provider.ui_model import OAuthResponsesChatOpenAI
from graph.subgraph.openui_output.catalog import CATALOG_PATH, load_openui_catalog
from graph.subgraph.openui_output.workflow import GeneratedUI, _compose_ui

DIRECTORY = Path(__file__).resolve().parent
ROOT = DIRECTORY.parents[2]
HOST = ROOT / "1-fe-host"
MODELS = ("gpt-6.1-terra", "gpt-6.2-sol", "gpt-6-luna")


class CompositionPromptCaptured(Exception):
    def __init__(self, messages):
        self.messages = messages


class CaptureCompositionPrompt:
    def with_structured_output(self, schema):
        assert schema is GeneratedUI
        return self

    async def ainvoke(self, messages):
        raise CompositionPromptCaptured(messages)


async def initial_messages(case):
    if "target" in case:
        return [
            SystemMessage(content=load_openui_catalog() + "\n" + EDIT_PROMPT),
            HumanMessage(content=to_json({
                "question": case["question"], "targetDeclarations": target_names(case),
                "editableRichTextBindings": [], "richTextState": {}, "references": [],
                "turnContext": None, "quote": None, "program": case["program"], "state": {},
                "observations": {},
            })),
        ]
    try:
        await _compose_ui(
            case["question"], {}, CaptureCompositionPrompt(), evidence=case["evidence"], host_evidence=False,
        )
    except CompositionPromptCaptured as captured:
        return captured.messages
    raise RuntimeError("Failed to capture the composition prompt")


def target_names(case):
    target = case.get("target")
    return [target] if isinstance(target, str) else (target or [])


def to_json(value):
    return json.dumps(value, ensure_ascii=False)


async def evaluate(source, case):
    targets = set(target_names(case))
    candidate = source
    scope_errors = []
    if targets:
        current = statements(case["program"])
        try:
            patch = scoped_patch(source, current, targets, set(case.get("protected", current)))
            if any(patch[name] == current[name] for name in targets):
                raise ValueError("Every target declaration must change.")
            candidate = render({**current, **patch})
        except ValueError as error:
            scope_errors.append(str(error))
            candidate = None

    process = await asyncio.create_subprocess_exec(
        "node", "--import", "tsx", str(DIRECTORY / "validate.ts"),
        cwd=HOST, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    data = {"source": source, "candidate": candidate, "mode": "edit" if targets else "create"}
    output, stderr = await process.communicate(to_json(data).encode())
    if process.returncode:
        raise RuntimeError(stderr.decode())
    result = json.loads(output)
    return {**result, "scope": scope_errors}


async def invoke(model, messages, target):
    params = {"include_raw": True, "method": "function_calling" if target else "json_schema"}
    if target:
        params["strict"] = False
    started = time.monotonic()
    try:
        response = await model.with_structured_output(GeneratedUI, **params).ainvoke(messages)
    except Exception as error:
        detail = getattr(error, "body", None)
        if isinstance(detail, dict):
            detail = detail.get("error", detail)
        return {
            "seconds": round(time.monotonic() - started, 3), "api_error": type(error).__name__,
            "http_status": getattr(error, "status_code", None),
            "provider_error_code": detail.get("code") if isinstance(detail, dict) else None,
        }
    raw = response["raw"]
    parsed = response["parsed"]
    return {
        "seconds": round(time.monotonic() - started, 3),
        "response_model": raw.response_metadata.get("model_name") or raw.response_metadata.get("model"),
        "usage": raw.usage_metadata,
        "program": parsed.program if parsed else None,
        "envelope_error": type(response["parsing_error"]).__name__ if not parsed else None,
        "returned_text": (raw.text or None) if not parsed else None,
    }


async def run_trial(model, case, initial):
    messages = list(initial)
    attempts = []
    for _ in range(2):
        attempt = await invoke(model, messages, case.get("target"))
        attempts.append(attempt)
        if "api_error" in attempt:
            break
        if attempt["program"] is None:
            messages.append(HumanMessage(content='Return a valid GeneratedUI JSON object with exactly one non-empty string field "program". Preserve the requested output.'))
            continue
        result = await evaluate(attempt["program"], case)
        attempt["validation"] = result
        issues = [error for errors in result.values() for error in errors]
        if not issues:
            break
        messages.append(HumanMessage(content=to_json({
            "task": (
                "Repair the patch with exactly the target declaration names. Keep existing named children."
                if "target" in case else
                "Repair the complete program using exact catalog signatures. Preserve content and requested visualizations."
            ),
            "invalidProgram": attempt["program"], "parserErrors": issues,
        })))
    return attempts


async def run(args):
    logging.getLogger("graph.subgraph.openui_output.workflow").disabled = True
    cases = json.loads(args.cases.read_text())
    messages = {case["id"]: await initial_messages(case) for case in cases}
    model_ids = args.models or MODELS
    clients = {
        name: OAuthResponsesChatOpenAI(
            model=name, base_url=args.proxy, api_key="chatgpt-oauth-placeholder",
            use_responses_api=True, streaming=True, timeout=120, max_retries=0,
            reasoning={"effort": "medium"},
        )
        for name in model_ids
    }
    jobs = [(name, case, repetition) for name in model_ids for case in cases
            for repetition in range(1, args.repeats + 1)]
    random.Random(20261209).shuffle(jobs)
    details = {
        "started_utc": datetime.now(timezone.utc).isoformat(), "models": model_ids, "effort": "medium",
        "cases": cases, "repetitions": args.repeats, "seed": 20261209, "concurrency": args.concurrency,
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "catalog_sha256": hashlib.sha256(CATALOG_PATH.read_bytes()).hexdigest(),
        "prompt_sha256": {case: hashlib.sha256(to_json([message.content for message in prompt]).encode()).hexdigest()
                          for case, prompt in messages.items()},
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    semaphore = asyncio.Semaphore(args.concurrency)
    with args.output.open("x", encoding="utf-8") as output:
        print(to_json({"run": details}), file=output, flush=True)

        async def execute(name, case, repetition):
            async with semaphore:
                attempts = await run_trial(clients[name], case, messages[case["id"]])
                item = {"model": name, "case": case["id"], "repetition": repetition, "attempts": attempts}
                print(to_json(item), file=output, flush=True)
                print(name, case["id"], repetition, len(attempts),
                      [attempt.get("api_error") or attempt.get("validation") or attempt.get("envelope_error")
                       for attempt in attempts], flush=True)

        await asyncio.gather(*(execute(*job) for job in jobs))


async def recheck(args):
    """Re-evaluate saved programs without additional model calls."""
    with args.recheck.open(encoding="utf-8") as source:
        header = json.loads(next(source))
        records = [json.loads(line) for line in source]
    cases = {case["id"]: case for case in header["run"]["cases"]}
    semaphore = asyncio.Semaphore(args.concurrency)

    async def update(record):
        async with semaphore:
            case = cases[record["case"]]
            for attempt in record["attempts"]:
                if attempt.get("program") is None:
                    continue
                evaluated = await evaluate(attempt["program"], case)
                if evaluated != attempt["validation"]:
                    attempt["validation_at_execution"] = attempt["validation"]
                    attempt["validation"] = evaluated
            return record

    records = await asyncio.gather(*(update(record) for record in records))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        print(to_json(header), file=output)
        for record in records:
            print(to_json(record), file=output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--recheck", type=Path)
    parser.add_argument("--model", dest="models", action="append", choices=MODELS)
    parser.add_argument("--cases", type=Path, default=DIRECTORY / "cases.json")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--proxy", default="http://127.0.0.1:2890/v1")
    options = parser.parse_args()
    if options.repeats < 1 or options.concurrency < 1:
        parser.error("repeats and concurrency must be positive")
    asyncio.run(recheck(options) if options.recheck else run(options))
