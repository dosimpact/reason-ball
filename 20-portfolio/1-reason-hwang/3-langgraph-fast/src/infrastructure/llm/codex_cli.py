"""Run a canvas turn with the signed-in Codex CLI and its turn-local MCP server."""

from __future__ import annotations

import asyncio
import json
import os
import signal
from pathlib import Path
from tempfile import TemporaryDirectory

from .canvas_runtime import CanvasAgentRequest


async def run_codex_cli(request: CanvasAgentRequest) -> str:
    # Only CLI authentication and the OS environment belong in the child.
    env = {
        key: os.environ[key]
        for key in (
            "PATH",
            "HOME",
            "USER",
            "TMPDIR",
            "LANG",
            "LC_ALL",
            "CODEX_HOME",
            "SSL_CERT_FILE",
            "SSL_CERT_DIR",
            "SYSTEMROOT",
        )
        if key in os.environ
    }
    with TemporaryDirectory(prefix="canvas-codex-") as cwd:
        answer_file = Path(cwd, "answer.txt")
        args = [
            "codex",
            "exec",
            "--ephemeral",
            "--ignore-user-config",
            "--ignore-rules",
            "--skip-git-repo-check",
            "--sandbox",
            "read-only",
            "--color",
            "never",
            "-c",
            'approval_policy="never"',
            "-c",
            'web_search="disabled"',
            "-c",
            f"mcp_servers.research_canvas.url={json.dumps(request.endpoint.url)}",
            "-c",
            "mcp_servers.research_canvas.required=true",
            "-c",
            'mcp_servers.research_canvas.default_tools_approval_mode="approve"',
        ]
        for feature in ("apps", "plugins", "shell_tool", "unified_exec", "multi_agent"):
            args.extend(["--disable", feature])
        process = await asyncio.create_subprocess_exec(
            *args,
            "-o",
            str(answer_file),
            "-",
            cwd=cwd,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            async with asyncio.timeout(request.timeout):
                await process.communicate(request.prompt.encode())
            if process.returncode:
                raise RuntimeError(
                    f"Codex CLI failed (exit {process.returncode}); check CLI login and MCP connection"
                )
            answer = answer_file.read_text().strip() if answer_file.is_file() else ""
            if not answer:
                raise RuntimeError("Codex CLI returned an empty answer")
            if request.on_text:
                await request.on_text(answer)
            return answer
        finally:
            if process.returncode is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await process.wait()
