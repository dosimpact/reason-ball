"""Serve one standalone research turn for local MCP clients."""

import argparse
import asyncio
import signal

from graph.agents.research_canvas_agent.nodes.canvas_mcp import open_canvas_mcp
from graph.agents.research_canvas_agent.nodes.deep_research import (
    ResearchResult,
    prepare_research,
)
from graph.agents.research_canvas_agent.nodes.turn_execution import _data_reader


def debug_turn(question: str):
    prepared = prepare_research(
        None, question, None, _data_reader, print, sec_pilot=False
    )
    if isinstance(prepared, ResearchResult):
        raise TypeError("Expected a prepared research turn, got a final result")
    # A standalone client has no draft or approval flow for filing ingestion.
    prepared.dependencies.guard.names.discard("collect_missing_sec_filings")
    return prepared


async def serve(question: str) -> None:
    turn = debug_turn(question)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGTERM, stop.set)
    try:
        async with open_canvas_mcp(turn.dependencies, turn.state) as endpoint:
            print(f"Streamable HTTP: {endpoint.url}", flush=True)
            print(f"{len(endpoint.tool_schemas)} tools. Ctrl+C to stop.", flush=True)
            await stop.wait()
    finally:
        loop.remove_signal_handler(signal.SIGTERM)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--question",
        default="최근 주가와 거래량을 조사해 줘.",
        help="Select the research tools for this question without running a model.",
    )
    try:
        asyncio.run(serve(parser.parse_args().question))
    except KeyboardInterrupt:
        pass
