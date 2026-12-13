import subprocess
import sys

import pytest

from infrastructure.llm import agy_auth
from infrastructure.llm.agy_acp import run_agy_acp
from infrastructure.llm.canvas_runtime import CanvasAgentRequest, CanvasMcpEndpoint


@pytest.fixture
def cli(tmp_path, monkeypatch):
    binary = tmp_path / "agy"
    binary.write_text(
        f"#!{sys.executable}\n"
        + """
import os, sys, time
from pathlib import Path

root = Path(__file__).parent
assert "GEMINI_API_KEY" not in os.environ
with (root / "calls").open("a") as f:
    print(" ".join(sys.argv[1:]), file=f)
if sys.argv[1:] == ["login", "--status"]:
    print("PRIVATE_ACCOUNT", file=sys.stderr)
    if (root / "slow").exists():
        time.sleep(30)
    sys.exit(int((root / "status").read_text()))
assert sys.argv[1:] == ["login"]
if (root / "fail").exists():
    sys.exit(1)
if not (root / "unchanged").exists():
    (root / "status").write_text("0")
"""
    )
    binary.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "ignored")
    (tmp_path / "status").write_text("1")
    return tmp_path


@pytest.mark.parametrize(
    ("initial", "args", "flag", "exit_code", "login_calls"),
    [
        (0, ["--ensure"], "", 0, []),
        (1, [], "", 1, []),
        (1, ["--ensure"], "", 0, ["login", "login --status"]),
        (1, ["--ensure"], "fail", 2, ["login"]),
        (1, ["--ensure"], "unchanged", 1, ["login", "login --status"]),
        (2, ["--ensure"], "", 2, []),
    ],
)
def test_login_command(cli, initial, args, flag, exit_code, login_calls):
    (cli / "status").write_text(str(initial))
    if flag:
        (cli / flag).touch()
    result = subprocess.run(
        [sys.executable, agy_auth.__file__, *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == exit_code
    assert "PRIVATE_ACCOUNT" not in result.stdout + result.stderr
    assert (cli / "calls").read_text().splitlines() == ["login --status", *login_calls]


@pytest.mark.asyncio
async def test_acp_signed_out_never_starts_login_or_agent(cli):
    request = CanvasAgentRequest(
        "secret", CanvasMcpEndpoint("http://127.0.0.1:1234/mcp", [])
    )
    with pytest.raises(agy_auth.LoginRequired, match="agy login"):
        await run_agy_acp(request)
    assert (cli / "calls").read_text().splitlines() == ["login --status"]


@pytest.mark.asyncio
async def test_missing_cli_and_timeout_are_not_login_prompts(cli):
    with pytest.raises(RuntimeError, match="not found"):
        await agy_auth.require_login(str(cli), {"PATH": str(cli / "missing")})
    (cli / "slow").touch()
    with pytest.raises(RuntimeError, match="timed out"):
        await agy_auth.require_login(str(cli), agy_auth.agy_environment(), timeout=0.5)
    assert (cli / "calls").read_text().splitlines() == ["login --status"]
