"""Opt-in serial graph run against public prompts and an empty in-memory canvas."""

import argparse
import asyncio
import json
import os
import re
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_core.callbacks import BaseCallbackHandler
from langgraph.checkpoint.memory import InMemorySaver

ROOT = Path(__file__).resolve().parents[2]


class Usage(BaseCallbackHandler):
    def __init__(self):
        self.calls = []

    def on_llm_end(self, response, **kwargs):
        self.calls.append(
            getattr(response.generations[0][0].message, "usage_metadata", None)
        )


async def capture(folder, i, q, settings):
    from graph.agents.research_canvas_agent.nodes.conversation import (
        project_conversation,
    )
    from graph.agents.research_canvas_agent.nodes.deep_research import research_brief
    from graph.agents.research_canvas_agent.workflow import build_research_canvas_agent
    from graph.identifiers import RESEARCH_CANVAS_COMMIT_NODE

    path = folder / "cases" / str(i)
    path.mkdir(parents=True, exist_ok=False)
    usage = Usage()
    state = {
        "configurable": {"thread_id": str(uuid.uuid4())},
        "recursion_limit": 60,
        "callbacks": [usage],
    }
    doc = {"id": "draft", "title": "QA", "ticker": "", "blocks": [], "conversation": []}
    evidence = {
        "id": i,
        "input": q,
        "mode": "graph",
        "startedAt": datetime.now(UTC).isoformat(),
        "model": settings.model,
        "blocks": [],
    }
    activities = {}
    start = time.monotonic()
    try:
        graph: Any = build_research_canvas_agent(
            canvas_agent=research_brief
        ).builder.compile(checkpointer=InMemorySaver())
        await graph.aupdate_state(
            state,
            {"canvasDocument": doc, "canvasRevision": 1},
            as_node=RESEARCH_CANVAS_COMMIT_NODE,
        )
        payload = {
            "question": q,
            "contextMode": "auto",
            "expectedRevision": 1,
            "turnId": str(uuid.uuid4()),
            "supportsExtendedCharts": True,
        }
        output = {}
        async with asyncio.timeout(220):
            async for channel, event in graph.astream(
                payload, state, stream_mode=["custom", "values"]
            ):
                if channel == "values":
                    output = event
                elif a := event.get("activity"):
                    activities[a["id"]] = {"name": a["name"], "status": a["status"]}
                elif event.get("type") == "answer":
                    evidence["chat"] = event.get("message")
        evidence["chat"] = project_conversation(output)[-1].get(
            "answer"
        ) or evidence.get("chat")
        doc = output["canvasDocument"]
        program = doc.get("program") or ""
        evidence["blocks"] = [
            {"id": b["id"], "label": b.get("title"), "program": b.get("program")}
            for b in doc.get("blocks", [])
        ]
        evidence["sourceUrls"] = sorted(
            set(
                re.findall(
                    r'https://[^"\\\s)]+', program + " " + (evidence["chat"] or "")
                )
            )
        )
        (path / "draft.json").write_text(
            json.dumps(
                {"document": doc, "revision": output["canvasRevision"]},
                ensure_ascii=False,
            )
        )
    except Exception as exc:  # noqa: BLE001 - keep each failed attempt in the corpus
        evidence["runnerError"] = type(exc).__name__
    evidence.update(
        elapsedMs=round((time.monotonic() - start) * 1000),
        activities=list(activities.values()),
    )
    if activities:
        evidence["toolCalls"] = len(activities)
    if usage.calls:
        evidence["modelResponses"] = len(usage.calls)
        for key, label in (("input_tokens", "inputTokens"), ("output_tokens", "outputTokens")):
            if all(x and isinstance(x.get(key), int) for x in usage.calls):
                evidence[label] = sum(x[key] for x in usage.calls)
    if usage.calls and all(x and "total_tokens" in x for x in usage.calls):
        evidence["tokens"] = sum(x["total_tokens"] for x in usage.calls)
        cached = [
            x.get("input_token_details", {}).get("cache_read") for x in usage.calls
        ]
        if all(isinstance(v, int) for v in cached):
            evidence["cachedTokens"] = sum(cached)
    (path / "evidence.json").write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2)
    )
    print(
        i,
        evidence["elapsedMs"],
        len(evidence["blocks"]),
        evidence.get("runnerError", "ok"),
        flush=True,
    )


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--only", type=int, nargs="+")
    parser.add_argument("--suite", choices=["fixed", "transfer", "variants"], default="fixed")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    os.environ.setdefault(
        "SEC_CHAT_UI_VALIDATOR_URL", "http://127.0.0.1:2983/api/sec-ui/validate"
    )
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGCHAIN_TRACING_V2"] = "false"
    from infrastructure.llm.chat_model import ChatModelSettings

    settings = ChatModelSettings.from_env()
    if settings.provider != "oauth-proxy" or settings.base_url not in (
        "http://127.0.0.1:2890/v1",
        "http://localhost:2890/v1",
    ):
        raise SystemExit("Local test proxy required")
    questions = json.loads(
        (
            ROOT.parent / "1-fe-host/llm-e2e/test-assets" / (args.suite + ".json")
        ).read_text()
    )
    for i, q in enumerate(questions, 1 if args.suite == "fixed" else 48):
        if not args.only or i in args.only:
            await capture(args.output, i, q, settings)


if __name__ == "__main__":
    asyncio.run(main())
