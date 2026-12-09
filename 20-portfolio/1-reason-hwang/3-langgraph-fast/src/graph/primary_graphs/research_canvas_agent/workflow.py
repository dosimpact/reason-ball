"""Assemble the Research Canvas graph and expose it to FastAPI and LangGraph."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from langgraph.graph import END, START, StateGraph

from graph.identifiers import (
    RESEARCH_CANVAS_COMMIT_NODE,
    RESEARCH_CANVAS_EXECUTE_NODE,
    RESEARCH_CANVAS_GRAPH_ID,
    RESEARCH_CANVAS_PREPARE_NODE,
)
from graph.primary_graphs.research_canvas_agent.node.commit_turn import (
    build_commit_turn,
)
from graph.primary_graphs.research_canvas_agent.node.deep_research import research_brief
from graph.primary_graphs.research_canvas_agent.node.execute_turn import (
    build_execute_turn,
)
from graph.primary_graphs.research_canvas_agent.node.prepare_turn import prepare_turn
from graph.primary_graphs.research_canvas_agent.node.turn_execution import (
    _data_reader,
    build_turn_execution,
)
from graph.primary_graphs.research_canvas_agent.schemas import ResearchCanvasQuery
from graph.primary_graphs.research_canvas_agent.state import (
    ResearchCanvasInput,
    ResearchCanvasOutput,
    ResearchCanvasState,
)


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
    execute_turn = build_execute_turn(
        canvas_agent=canvas_agent, execute=execute, run_connected_canvas=run_connected_canvas,
    )

    commit_turn = build_commit_turn(execute_turn)

    graph = StateGraph(ResearchCanvasState, input_schema=ResearchCanvasInput, output_schema=ResearchCanvasOutput)
    graph.add_node(RESEARCH_CANVAS_PREPARE_NODE, prepare_turn)
    graph.add_node(RESEARCH_CANVAS_EXECUTE_NODE, execute_turn)
    graph.add_node(RESEARCH_CANVAS_COMMIT_NODE, commit_turn)
    graph.add_edge(START, RESEARCH_CANVAS_PREPARE_NODE)
    graph.add_edge(RESEARCH_CANVAS_PREPARE_NODE, RESEARCH_CANVAS_EXECUTE_NODE)
    graph.add_edge(RESEARCH_CANVAS_EXECUTE_NODE, RESEARCH_CANVAS_COMMIT_NODE)
    graph.add_edge(RESEARCH_CANVAS_COMMIT_NODE, END)
    return graph.compile(name=RESEARCH_CANVAS_GRAPH_ID)


research_canvas_agent = build_research_canvas_agent(canvas_agent=research_brief)
