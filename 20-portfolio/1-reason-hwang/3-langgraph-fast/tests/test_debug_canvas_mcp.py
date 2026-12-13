import asyncio
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest
from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client


@pytest.mark.asyncio
async def test_standalone_canvas_mcp_lists_and_calls_tools_then_releases_port():
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "scripts/debug_canvas_mcp.py",
        "--question",
        "AAPL 10-K SEC 공시를 조사해 줘.",
        cwd=Path(__file__).resolve().parents[1],
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        assert process.stdout
        async with asyncio.timeout(45):
            async for line in process.stdout:
                if line.startswith(b"Streamable HTTP: "):
                    url = line.decode().split()[-1]
                    break
            else:
                pytest.fail("Debug server exited before publishing its URL")
            address = urlsplit(url)
            assert address.hostname == "127.0.0.1" and address.port
            async with (
                httpx.AsyncClient(trust_env=False) as http,
                streamable_http_client(url, http_client=http) as (read, write, _),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                names = {tool.name for tool in (await session.list_tools()).tools}
                assert {"canvas_prompt_catalog", "read_market_closes"} <= names
                assert not names.intersection(
                    {
                        "collect_missing_sec_filings",
                        "edit_canvas",
                        "add_canvas_template",
                    }
                )
                result = await session.call_tool(
                    "canvas_prompt_catalog", {"action": "list"}
                )
                assert not result.isError and isinstance(
                    result.content[0], types.TextContent
                )
                assert json.loads(result.content[0].text)["status"] == "ready"
    finally:
        if process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), 5)
            except TimeoutError:
                process.kill()
                await process.wait()
    assert process.returncode == 0
    with pytest.raises(ConnectionRefusedError):
        await asyncio.open_connection(address.hostname, address.port)
