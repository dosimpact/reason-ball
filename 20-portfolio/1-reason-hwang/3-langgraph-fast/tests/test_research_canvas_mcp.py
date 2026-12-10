import json

import httpx
import pytest
from langchain_core.tools import tool
from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client

from graph.primary_graphs.research_canvas_agent.node.canvas_mcp import open_canvas_mcp
from graph.primary_graphs.research_canvas_agent.node.deep_research import (
    _research_inputs,
    _ResearchTools,
)


@tool
def read_market_closes(symbol: str) -> dict:
    """Read market closes for a symbol."""
    return {
        "status": "ready",
        "rows": [{"symbol": symbol, "close": 123.45}],
        "source": "fixture",
    }


@tool
def edit_canvas() -> dict:
    """Stage a verified canvas edit."""
    return {"status": "staged"}


def turn():
    tools = [read_market_closes, edit_canvas]
    guard = _ResearchTools(
        {tool.name for tool in tools},
        {"read_market_closes"},
        {"read_market_closes"},
        lambda _: None,
        None,
        lambda: False,
    )
    return _research_inputs(
        None, tools, guard, "Research", {"question": "Find the closing price."}, ()
    )


@pytest.mark.asyncio
async def test_mcp_calls_existing_guarded_tools_and_keeps_observations_scoped_to_turn():
    context, state = turn()
    other_context, other_state = turn()
    async with (
        open_canvas_mcp(context, state) as first,
        open_canvas_mcp(other_context, other_state) as second,
        httpx.AsyncClient(trust_env=False) as http,
    ):
        # A capability for another active turn grants no access on this port.
        wrong = first.url.rsplit("/", 1)[0] + "/" + second.url.rsplit("/", 1)[1]
        assert (await http.post(wrong)).status_code == 404
        async with (
            streamable_http_client(first.url, http_client=http) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            definitions = {
                tool.name: tool for tool in (await session.list_tools()).tools
            }
            assert set(definitions) == {"read_market_closes", "edit_canvas"}
            assert definitions["read_market_closes"].inputSchema["required"] == [
                "symbol"
            ]
            invalid = await session.call_tool("read_market_closes", {})
            assert invalid.isError and isinstance(invalid.content[0], types.TextContent)
            assert "symbol: Field required" in invalid.content[0].text
            assert context.guard.reads == 0
            read_result = await session.call_tool(
                "read_market_closes", {"symbol": "NVDA"}
            )
            assert not read_result.isError, read_result.content
            assert isinstance(read_result.content[0], types.TextContent)
            preview = json.loads(read_result.content[0].text)
            observed = context.guard.observations[preview["observationId"]]
            assert observed["payload"]["rows"] == [{"symbol": "NVDA", "close": 123.45}]
            assert observed["source"] == "fixture"
            assert not other_context.guard.observations
            assert not (await session.call_tool("edit_canvas", {})).isError
            assert not (await session.list_tools()).tools
            assert (
                await session.call_tool("read_market_closes", {"symbol": "AAPL"})
            ).isError
    async with httpx.AsyncClient(trust_env=False) as http:
        with pytest.raises(httpx.ConnectError):
            await http.post(first.url)
