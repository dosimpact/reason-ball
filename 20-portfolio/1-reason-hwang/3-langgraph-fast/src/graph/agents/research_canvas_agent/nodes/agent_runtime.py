"""Dispatch a whole canvas investigation to a CLI-owned agent session."""

import asyncio
import os
import time
from pathlib import Path
from typing import Literal

from langchain_core.messages import AIMessage

from graph.shared.prompt_loader import read_prompt
from infrastructure.llm.canvas_runtime import CanvasAgentRequest, CanvasAgentRunner

from .openui.edit_validation import edit_deadline

_CLI_PROMPT = read_prompt(Path(__file__).resolve().parent.parent / "prompts" / "cli-research.md")

CanvasAgentRuntime = Literal["codex-cli", "agy-acp"]


def selected_agent_runtime() -> CanvasAgentRuntime | None:
    value = os.getenv("RESEARCH_CANVAS_AGENT_RUNTIME", "").strip()
    if not value:
        return None
    if value in ("codex-cli", "agy-acp"):
        return value
    raise ValueError("RESEARCH_CANVAS_AGENT_RUNTIME must be codex-cli or agy-acp")


async def run_agent_research(runtime: CanvasAgentRuntime, prepared):
    from infrastructure.llm.agy_acp import run_agy_acp
    from infrastructure.llm.codex_cli import run_codex_cli

    from .canvas_mcp import open_canvas_mcp

    run: CanvasAgentRunner = run_codex_cli if runtime == "codex-cli" else run_agy_acp
    messages = [*prepared.state["messages"], *prepared.dependencies.skill_messages]
    prompt = "\n\n".join(message.text for message in messages)
    prompt += "\n\n" + _CLI_PROMPT
    token = edit_deadline.set(prepared.deadline)
    guard = prepared.dependencies.guard
    try:
        remaining = max(0.0, prepared.deadline - time.monotonic())
        async with asyncio.timeout(remaining) as budget:
            def cap_summary():
                if budget.expired():
                    return
                left = min(
                    max(0.0, prepared.deadline - time.monotonic()),
                    guard.summary_timeout() or 0.0,
                )
                budget.reschedule(asyncio.get_running_loop().time() + left)

            guard.on_edit_validated = cap_summary
            async with open_canvas_mcp(prepared.dependencies, prepared.state) as endpoint:
                answer = await run(CanvasAgentRequest(
                    prompt=prompt, endpoint=endpoint, timeout=max(0.0, prepared.deadline - time.monotonic()),
                ))
        if guard.sec_rechecks:
            raise ValueError("공시 수집 후 필수 재조회를 마치지 못했습니다.")
        return prepared.finish(AIMessage(content=answer))
    except TimeoutError as error:
        if guard.followup_edit and guard.validated_edit and not guard.sec_rechecks:
            return prepared.fail(error)
        raise
    finally:
        guard.on_edit_validated = None
        edit_deadline.reset(token)
