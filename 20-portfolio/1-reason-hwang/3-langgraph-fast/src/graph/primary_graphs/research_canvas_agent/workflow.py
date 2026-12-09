"""Assemble the Research Canvas graph and expose it to FastAPI and LangGraph."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from langgraph.graph import END, START, StateGraph

from graph.identifiers import (
    RESEARCH_CANVAS_COMMIT_NODE,
    RESEARCH_CANVAS_GRAPH_ID,
    RESEARCH_CANVAS_PREPARE_NODE,
)
from graph.primary_graphs.research_canvas_agent.node.commit_turn import (
    build_commit_turn,
)
from graph.primary_graphs.research_canvas_agent.node.deep_research import research_brief
from graph.primary_graphs.research_canvas_agent.node.prepare_turn import prepare_turn
from graph.primary_graphs.research_canvas_agent.node.turn_execution import (
    _data_reader,
    build_turn_execution,
)
from graph.primary_graphs.research_canvas_agent.node.turn_nodes import (
    SKILL_METADATA_NODE,
    SKILL_PIN_NODE,
    TODO_VALIDATION_NODE,
    TURN_STAGE_NODES,
    build_turn_nodes,
    canvas_model,
    canvas_tools,
    canvas_validate_todos,
    finalize_research,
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
    load_skills, pin_skills, start_research, render_response, apply_layout, select_route = build_turn_nodes(
        canvas_agent=canvas_agent, execute=execute, run_connected_canvas=run_connected_canvas,
    )
    graph = StateGraph(ResearchCanvasState, input_schema=ResearchCanvasInput, output_schema=ResearchCanvasOutput)
    graph.add_node(RESEARCH_CANVAS_PREPARE_NODE, prepare_turn)
    graph.add_node(SKILL_METADATA_NODE, load_skills)
    graph.add_node(SKILL_PIN_NODE, pin_skills)
    graph.add_node("prepare_research", start_research, destinations=("model", "tools", "finalize_research"))
    graph.add_node("model", canvas_model, destinations=("model", TODO_VALIDATION_NODE, "finalize_research"))
    graph.add_node(TODO_VALIDATION_NODE, canvas_validate_todos)
    graph.add_node("tools", canvas_tools, destinations=("model", "finalize_research"))
    graph.add_node("finalize_research", finalize_research)
    graph.add_node("respond_without_draft", render_response)
    graph.add_node("answer_canvas", render_response)
    graph.add_node("apply_canvas_layout", apply_layout)
    graph.add_node(RESEARCH_CANVAS_COMMIT_NODE, build_commit_turn(SKILL_METADATA_NODE), destinations=(SKILL_METADATA_NODE,))
    graph.add_edge(START, RESEARCH_CANVAS_PREPARE_NODE)
    graph.add_edge(RESEARCH_CANVAS_PREPARE_NODE, SKILL_METADATA_NODE)
    graph.add_edge(SKILL_METADATA_NODE, SKILL_PIN_NODE)
    graph.add_conditional_edges(SKILL_PIN_NODE, select_route, ["prepare_research", *TURN_STAGE_NODES[1:]])
    graph.add_edge(TODO_VALIDATION_NODE, "tools")
    for node in TURN_STAGE_NODES:
        graph.add_edge(node, RESEARCH_CANVAS_COMMIT_NODE)
    graph.add_edge(RESEARCH_CANVAS_COMMIT_NODE, END)
    # The model-call budget remains enforced by the research loop. Leave room for
    # validation and tool nodes to execute between model calls.
    return graph.compile(name=RESEARCH_CANVAS_GRAPH_ID).with_config(recursion_limit=48)


research_canvas_agent = build_research_canvas_agent(canvas_agent=research_brief)
