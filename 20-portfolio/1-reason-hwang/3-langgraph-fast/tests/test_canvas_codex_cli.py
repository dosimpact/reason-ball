import asyncio
import os
import sys

import pytest

from infrastructure.llm.canvas_runtime import CanvasAgentRequest, CanvasMcpEndpoint
from infrastructure.llm.codex_cli import run_codex_cli


@pytest.fixture
def fake_cli(tmp_path, monkeypatch):
    def install(body):
        cli = tmp_path / "codex"
        cli.write_text(f"#!{sys.executable}\n" + body)
        cli.chmod(0o700)

    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("SEC_TEST_SECRET", "unrelated-server-variable")
    return install


ENDPOINT = CanvasMcpEndpoint("http://127.0.0.1:1234/mcp", [])


@pytest.mark.asyncio
async def test_cli_receives_prompt_and_only_the_turn_server(fake_cli):
    fake_cli("""import os, pathlib, sys
assert 'SEC_TEST_SECRET' not in os.environ
assert '--ephemeral' in sys.argv and '--ignore-user-config' in sys.argv
assert 'mcp_servers.research_canvas.url="http://127.0.0.1:1234/mcp"' in sys.argv
answer = pathlib.Path(sys.argv[sys.argv.index('-o') + 1])
answer.write_text('answer: ' + sys.stdin.read())
""")
    seen = []

    async def collect(text):
        seen.append(text)

    answer = await run_codex_cli(CanvasAgentRequest("질문", ENDPOINT, on_text=collect))
    assert seen == [answer] == ["answer: 질문"]


@pytest.mark.asyncio
async def test_cli_error_is_not_an_answer(fake_cli):
    fake_cli("raise SystemExit(9)")
    with pytest.raises(RuntimeError, match="exit 9"):
        await run_codex_cli(CanvasAgentRequest("질문", ENDPOINT))


@pytest.mark.asyncio
async def test_cli_times_out(fake_cli):
    fake_cli("import time\ntime.sleep(30)")
    with pytest.raises(asyncio.TimeoutError):
        await run_codex_cli(CanvasAgentRequest("질문", ENDPOINT, timeout=0.2))


@pytest.mark.parametrize("url", [
    "https://127.0.0.1:1234/mcp",
    "http://example.org/mcp",
    "http://user@127.0.0.1/mcp",
])
def test_shared_runtime_rejects_mcp_endpoints_outside_the_turn(url):
    with pytest.raises(ValueError, match="turn-local"):
        CanvasMcpEndpoint(url, [])
