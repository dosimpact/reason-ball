"""Inspectable LangGraph nodes for the bounded Research Canvas tool loop."""

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any, Literal

from langchain.agents.middleware import TodoListMiddleware
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from langgraph.runtime import Runtime
from langgraph.types import Command
from typing_extensions import TypedDict

from ..tools.prompt_catalog import MAX_CATALOG_CALLS, canvas_prompt_catalog
from .provider_tool_search import (
    ResearchToolSearch,
    ToolSearchRejected,
    search_only_response,
)


class ResearchModelTurnLimit(TimeoutError):
    """The research model exhausted its call budget."""


@dataclass(frozen=True)
class ResearchLoopContext:
    model: ResearchToolSearch
    tools: list
    guard: Any
    planning: TodoListMiddleware
    tool_node: ToolNode
    skill_messages: list[HumanMessage] | tuple[HumanMessage, ...]
    max_model_turns: int


class ResearchLoopState(TypedDict, total=False):
    messages: list[BaseMessage]
    todos: list[dict]
    todo_errors: dict
    model_turns: int
    catalog_turns: int
    route: Literal["model", "validate_todos", "__end__"]
    answer: BaseMessage


def apply_skills(state: ResearchLoopState, runtime: Runtime[ResearchLoopContext]):
    return {"messages": [*state["messages"], *runtime.context.skill_messages]}


async def call_model(state: ResearchLoopState, runtime: Runtime[ResearchLoopContext]):
    context = runtime.context
    turns = state.get("model_turns", 0)
    if turns == context.max_model_turns:
        raise ResearchModelTurnLimit
    messages = state["messages"]
    available = context.guard.available_tools(context.tools, messages, state.get("todos", []))
    # Keep one text-only response for synthesis rather than starting another expensive read.
    if (context.guard.observations and not context.guard.sec_rechecks
            and (turns + 1 >= context.max_model_turns or time.monotonic() >= context.guard.synthesis_at)):
        available = []
        messages = [*messages, HumanMessage(content=(
            "Finish now with verified partial results, observation dates, units, sources and explicit gaps. "
            "Mention only edits already confirmed staged. No further tools."
        ))]
    required_reads = {read[0] for read in context.guard.sec_rechecks.values()}
    summary_timeout = context.guard.summary_timeout()
    if summary_timeout is not None:
        if summary_timeout <= 0:
            raise ResearchModelTurnLimit
        available = []
        messages = [*messages, HumanMessage(content=(
            "The canvas edit is validated. Reply briefly with its actual changes, verified values "
            "and explicit gaps. Do not call tools or claim additional edits."
        ))]
    try:
        async with asyncio.timeout(summary_timeout):
            answer = await context.model.ainvoke(messages, available, context.guard.evidence_names - required_reads)
    except ToolSearchRejected:
        if summary_timeout is not None:
            raise ResearchModelTurnLimit from None
        return {"model_turns": turns + 1, "route": "model"}
    if summary_timeout is not None and (search_only_response(answer) or getattr(answer, "tool_calls", None)):
        raise ResearchModelTurnLimit
    if search_only_response(answer):
        return {"model_turns": turns + 1, "route": "model", "messages": [*messages, answer]}
    if not isinstance(answer, AIMessage) or not answer.tool_calls:
        if not context.guard.sec_rechecks:
            return {"model_turns": turns + 1, "route": END, "answer": answer}
        reminder = HumanMessage(content=(
            "Complete the required filing re-read before finalizing. Replay these exact "
            f"tool calls: {json.dumps(list(context.guard.sec_rechecks.values()), ensure_ascii=False)}"
        ))
        return {"model_turns": turns + 1, "route": "model", "messages": [*messages, reminder]}
    # A catalog-only exchange uses its own bounded allowance so walking a directory
    # and reading a rule still leaves a full research and editing budget.
    catalog_turns = state.get("catalog_turns", 0)
    if catalog_turns < MAX_CATALOG_CALLS and all(call["name"] == canvas_prompt_catalog.name for call in answer.tool_calls):
        return {"catalog_turns": catalog_turns + 1, "route": "validate_todos", "messages": [*messages, answer]}
    if turns + 1 == context.max_model_turns:
        raise ResearchModelTurnLimit
    return {"model_turns": turns + 1, "route": "validate_todos", "messages": [*messages, answer]}


def validate_todos(state: ResearchLoopState, runtime: Runtime[ResearchLoopContext]):
    rejected = runtime.context.planning.after_model({"messages": state["messages"]}, Runtime()) or {}
    return {"todo_errors": {message.tool_call_id: message for message in rejected.get("messages", [])}}


async def run_tools(state: ResearchLoopState, runtime: Runtime[ResearchLoopContext]):
    messages = state["messages"]
    todos = state.get("todos", [])
    output = await runtime.context.tool_node.ainvoke(
        {"messages": messages, "todos": todos, "todo_errors": state["todo_errors"]},
        runtime=Runtime(),
    )
    additions = []
    for result in output if isinstance(output, list) else [output]:
        if isinstance(result, Command):
            todos = result.update["todos"]
            additions.extend(result.update["messages"])
        else:
            additions.extend(result["messages"])
    return {"messages": [*messages, *additions], "todos": todos}


def build_research_loop():
    graph = StateGraph(ResearchLoopState, context_schema=ResearchLoopContext)
    graph.add_node("apply_skills", apply_skills)
    graph.add_node("model", call_model)
    graph.add_node("validate_todos", validate_todos)
    graph.add_node("tools", run_tools)
    graph.add_edge(START, "apply_skills")
    graph.add_edge("apply_skills", "model")
    graph.add_conditional_edges("model", lambda state: state["route"], ["model", "validate_todos", END])
    graph.add_edge("validate_todos", "tools")
    graph.add_edge("tools", "model")
    return graph.compile(name="research_loop")


research_loop = build_research_loop()
