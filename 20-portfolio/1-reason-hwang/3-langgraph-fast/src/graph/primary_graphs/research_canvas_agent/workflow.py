"""Assemble the Research Canvas graph and expose it to FastAPI and LangGraph."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from langgraph.graph import END, START, StateGraph

from graph.identifiers import (
    RESEARCH_CANVAS_COMMIT_NODE,
    RESEARCH_CANVAS_GRAPH_ID,
    RESEARCH_CANVAS_PREPARE_NODE,
)

from .node.commit_turn import build_commit_turn
from .node.deep_research import research_brief
from .node.prepare_turn import prepare_turn
from .node.turn_execution import _data_reader, build_turn_execution
from .schemas import ResearchCanvasQuery
from .state import ResearchCanvasInput, ResearchCanvasState


def build_research_canvas_agent(
    *,
    model=None,
    validator=None,
    researcher=None,
    canvas_agent=None,
    reader: Callable[[ResearchCanvasQuery], Awaitable[dict]] = _data_reader,
):
    execute, run_connected_canvas = build_turn_execution(
        model=model, validator=validator, researcher=researcher, canvas_agent=canvas_agent, reader=reader,
    )
    commit_turn = build_commit_turn(
        canvas_agent=canvas_agent, execute=execute, run_connected_canvas=run_connected_canvas,
    )

    graph = StateGraph(ResearchCanvasState, input_schema=ResearchCanvasInput)
    graph.add_node(RESEARCH_CANVAS_PREPARE_NODE, prepare_turn)
    graph.add_node(RESEARCH_CANVAS_COMMIT_NODE, commit_turn)
    graph.add_edge(START, RESEARCH_CANVAS_PREPARE_NODE)
    graph.add_edge(RESEARCH_CANVAS_PREPARE_NODE, RESEARCH_CANVAS_COMMIT_NODE)
    graph.add_edge(RESEARCH_CANVAS_COMMIT_NODE, END)
    return graph.compile(name=RESEARCH_CANVAS_GRAPH_ID)


research_canvas_agent = build_research_canvas_agent(canvas_agent=research_brief)
