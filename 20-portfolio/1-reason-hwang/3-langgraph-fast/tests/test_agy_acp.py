import asyncio
import json
import logging
import os
import sys
from pathlib import Path

import pytest
from mcp.types import Tool

from infrastructure.llm.agy_acp import run_agy_acp
from infrastructure.llm.canvas_runtime import CanvasAgentRequest, CanvasMcpEndpoint

ENDPOINT = CanvasMcpEndpoint(
    "http://127.0.0.1:1234/mcp", [Tool(name="lookup", inputSchema={"type": "object"})]
)


@pytest.fixture
def agy_cli(tmp_path, monkeypatch):
    """Drive the real stdio transport with a deterministic ACP peer."""
    binary = tmp_path / "agy"
    binary.write_text(
        f"#!{sys.executable}\n"
        + r"""
import json, os, sys
from pathlib import Path

folder = Path(__file__).parent
if sys.argv[1:] == ["login", "--status"]:
    (folder / "checked").touch()
    sys.exit(0)
assert sys.argv[1] == "acp" and (folder / "checked").exists()
def send(**message):
    print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)
def update(kind, text, session="s1"):
    send(method="session/update", params={"sessionId":session, "update":{
        "sessionUpdate":kind, "content":{"type":"text","text":text}}})
def permission(name, server):
    send(id=55, method="session/request_permission", params={"sessionId":"s1",
        "toolCall":{"kind":"execute","name":name,"rawInput":{"ToolName":"lookup","ServerName":server}},
        "options":[{"kind":"allow_once","optionId":"allow"}]})
    with (folder / "outcomes").open("a") as file:
        print(json.loads(input())["result"]["outcome"]["outcome"], file=file)
(folder / "process").write_text(json.dumps({"pid":os.getpid(),"cwd":os.getcwd(),"args":sys.argv[1:]}))
model, effort = "gemini-4-neon", "high"
for line in sys.stdin:
    msg=json.loads(line)
    method=msg["method"]
    if method=="session/cancel":
        (folder / "cancel").touch()
        break
    if method=="initialize":
        result={"protocolVersion":1,"agentCapabilities":{"mcpCapabilities":{"http":True}}}
    elif method=="session/new":
        (folder / "servers").write_text(json.dumps(msg["params"]["mcpServers"]))
        result={"sessionId":"s1"}
    elif method=="session/set_mode":
        result={}
    elif method=="session/set_config_option":
        config=msg["params"]
        assert config["sessionId"]=="s1"
        if config["configId"]=="model":
            model=config["value"]
        elif config["configId"]=="thought_level":
            effort=config["value"]
            if (folder / "ignore-effort").exists(): effort="high"
            if (folder / "reset-model").exists(): model="gemini-4-neon"
        result={"configOptions":[{"id":"model","currentValue":model},{"id":"thought_level","currentValue":effort}]}
    elif method=="session/prompt":
        assert (model, effort)==("gemini-4-hydrogen", "medium")
        text=msg["params"]["prompt"][0]["text"]
        (folder / "prompt").write_text(text)
        if text.splitlines()[0]=="wait":
            (folder / "waiting").touch()
            continue
        if text.splitlines()[0]=="error":
            send(id=msg["id"],error={"code":-31999,"message":"SENSITIVE"})
            continue
        permission("call_mcp_tool", "research_canvas")
        permission("call_mcp_tool", "other")
        permission("terminal", "research_canvas")
        update("agent_thought_chunk", "private reasoning")
        update("agent_message_chunk", "other turn", "s2")
        update("agent_message_chunk", "one ")
        update("agent_message_chunk", "two")
        result={"stopReason":"end_turn"}
    send(id=msg["id"],result=result)
"""
    )
    binary.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    return tmp_path


@pytest.mark.asyncio
async def test_task_only_accepts_own_session_answer_and_mcp_permissions(
    agy_cli, caplog
):
    caplog.set_level(logging.INFO, logger="infrastructure.llm.agy_acp")
    chunks = []

    async def receive(text):
        chunks.append(text)

    servers = [
        {
            "type": "http",
            "name": "research_canvas",
            "url": "http://127.0.0.1:1234/mcp",
            "headers": [],
        }
    ]
    assert (
        await run_agy_acp(CanvasAgentRequest("do research", ENDPOINT, on_text=receive))
        == "one two"
    )
    assert (
        json.loads((agy_cli / "prompt").read_text().splitlines()[-1])[0]["name"]
        == "lookup"
    )
    assert "confirmed model=gemini-4-hydrogen thought_level=medium" in caplog.text
    assert chunks == ["one ", "two"]
    assert (agy_cli / "outcomes").read_text().splitlines() == [
        "selected",
        "cancelled",
        "cancelled",
    ]
    assert json.loads((agy_cli / "servers").read_text()) == servers
    launch = json.loads((agy_cli / "process").read_text())
    assert "--sandbox" in launch["args"]
    assert not Path(launch["cwd"]).exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("cancel", [True, False])
async def test_task_timeout_and_cancellation_reap_session(agy_cli, cancel):
    task = asyncio.create_task(
        run_agy_acp(
            CanvasAgentRequest("wait", ENDPOINT, timeout=2 if not cancel else 20)
        )
    )
    async with asyncio.timeout(5):
        while not (agy_cli / "waiting").exists():
            await asyncio.sleep(0.01)
    if cancel:
        task.cancel()
    with pytest.raises(asyncio.CancelledError if cancel else TimeoutError):
        await task
    assert (agy_cli / "cancel").exists()
    launch = json.loads((agy_cli / "process").read_text())
    assert not Path(launch["cwd"]).exists()
    with pytest.raises(ProcessLookupError):
        os.kill(launch["pid"], 0)


@pytest.mark.asyncio
async def test_provider_error_excludes_raw_data(agy_cli):
    with pytest.raises(RuntimeError, match=r"session/prompt failed \(-31999\)$"):
        await run_agy_acp(CanvasAgentRequest("error", ENDPOINT))


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["ignore-effort", "reset-model"])
async def test_unconfirmed_model_never_receives_the_prompt(agy_cli, failure):
    (agy_cli / failure).touch()
    with pytest.raises(RuntimeError, match="AGY ACP did not confirm"):
        await run_agy_acp(CanvasAgentRequest("do research", ENDPOINT))
    assert not (agy_cli / "prompt").exists()
