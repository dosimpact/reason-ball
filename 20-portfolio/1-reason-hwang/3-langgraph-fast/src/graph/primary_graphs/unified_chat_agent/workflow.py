"""One native conversation graph and business agent across TA and SEC."""

import logging
from typing import cast
from uuid import uuid4

from deepagents import create_deep_agent
from langchain.agents.middleware import wrap_model_call, wrap_tool_call
from langchain.agents.middleware.types import InputAgentState
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from domains.sec_chat.follow_ups import suggest_follow_ups
from domains.sec_modeling_agent.tools import build_sec_modeling_test_tools
from domains.sec_tools.research_answer import build_verified_research_answer
from domains.sec_tools.tools import build_sec_tools, compact
from domains.technical_analysis.request import AnalysisRequest
from graph.identifiers import UNIFIED_CHAT_GRAPH_ID
from graph.primary_graphs.sec_deep_agent.presentation import verified_financial_program
from graph.primary_graphs.talib_agent.completion import (
    comparison_requirements,
    missing_comparisons,
)
from graph.primary_graphs.talib_agent.presentation import build_presentation_context
from graph.primary_graphs.talib_agent.tools import build_tools as build_native_tools
from graph.primary_graphs.technical_analysis_agent.tools import (
    build_tools as build_chart_tools,
)
from graph.primary_graphs.technical_analysis_agent.tools import execute_analysis_request
from graph.primary_graphs.technical_analysis_canvas_agent.nodes import (
    build_canvas_nodes,
)
from graph.provider.chat_model import chat_model
from graph.subgraph.openui_output.workflow import OutputState, build_output_graph

from .prompt import SYSTEM
from .sec_authorization import sec_write_authorized
from .sec_evidence import build_sec_item_tool
from .state import UnifiedBusinessState, UnifiedChatInput, UnifiedChatState

logger = logging.getLogger(__name__)


def _turn_messages(state):
    messages = state.get("messages", [])
    for index in range(len(messages) - 1, -1, -1):
        if isinstance(messages[index], HumanMessage):
            return str(messages[index].content), messages[index + 1 :]
    return "", []


def _answer(state):
    _, turn = _turn_messages(state)
    return "\n".join(
        str(message.content)
        for message in turn
        if isinstance(message, AIMessage) and not message.tool_calls and message.content
    )


def _sec_evidence(state, sec_tool_names):
    _, turn = _turn_messages(state)
    evidence = []
    for message in turn:
        if not isinstance(message, ToolMessage) or message.name not in sec_tool_names:
            continue
        if message.status == "error":
            continue
        # Use the actual model-visible filing excerpt, never its complete raw artifact.
        evidence.append({"tool": message.name, "data": compact(str(message.content))})
    return evidence[-6:]


def _build_business(model, tools):
    allowed = {tool.name for tool in tools} | {"write_todos"}

    @wrap_model_call
    async def business_tools_only(request, handler):
        visible = [
            tool
            for tool in request.tools
            if tool.name in allowed
            and sec_write_authorized(tool.name, request.state.get("messages", []))
        ]
        return await handler(request.override(tools=visible))

    @wrap_tool_call
    async def enforce_business_tools(request, handler):
        call = request.tool_call
        if call["name"] not in allowed or not sec_write_authorized(
            call["name"], request.state.get("messages", [])
        ):
            return ToolMessage(
                name=call["name"],
                tool_call_id=call["id"],
                status="error",
                content="This tool is unavailable or requires an explicit action in the current user request.",
            )
        return await handler(request)

    if isinstance(model, ChatOpenAI):
        model = model.model_copy(
            update={
                "model_kwargs": {**model.model_kwargs, "parallel_tool_calls": False}
            }
        )
    return create_deep_agent(
        model=model,
        tools=tools,
        middleware=[business_tools_only, enforce_business_tools],
        state_schema=UnifiedBusinessState,
        system_prompt=SYSTEM,
        name="unified_chat_business",
    )


def _business_update(state, result):
    before = {message.id: message for message in state.get("messages", [])}
    messages = [
        message
        for message in result.get("messages", [])
        if before.get(message.id) != message
    ]
    return {
        **{
            key: value
            for key, value in result.items()
            if key in UnifiedChatState.__annotations__
        },
        "messages": messages,
    }


def build_unified_chat_agent(
    *,
    model=None,
    client=None,
    validator=None,
    agent=None,
    fetcher=None,
    chart_engine=None,
    native_engine=None,
    followups=None,
    activity=None,
):
    model = model or chat_model()
    chart_args = {"engine": chart_engine}
    if fetcher is not None:
        chart_args["fetcher"] = fetcher
    chart_tools = build_chart_tools(**chart_args)
    native_tools = build_native_tools(
        fetcher=fetcher, engine=native_engine, price_tool_name="get_talib_price_ohlcv"
    )
    sec_tools = {
        tool.name: tool
        for tool in [
            *build_sec_modeling_test_tools(client, activity),
            *build_sec_tools(client, activity, include_arguments=True),
            build_sec_item_tool(client),
        ]
    }
    business = agent or _build_business(
        model, [*chart_tools, *native_tools, *sec_tools.values()]
    )
    prepare_canvas, explain_canvas, analyze_canvas, present_canvas = build_canvas_nodes(
        model, business, chart_tools, validator
    )
    output = build_output_graph(model, validator=validator)
    recommend = followups or suggest_follow_ups

    async def prepare(state):
        updates = {
            "analysis_result": None,
            "analysis_error": None,
            "presentation": None,
            "canvas_report_id": None,
            "current_result_ids": [],
            "followUps": [],
            "followUpsStatus": "pending",
            "canvas_route": "business",
            "sec_report": None,
        }
        if state.get("canvas_context") not in (None, {}):
            updates.update(await prepare_canvas(state))
        return updates

    async def run_business(state):
        if state.get("analysis_request") is not None:
            try:
                request = AnalysisRequest.model_validate(state["analysis_request"])
                result = await execute_analysis_request(state, chart_tools, request)
                return {**result, "analysis_request": None}
            except ValueError as error:
                return {
                    "analysis_request": None,
                    "analysis_error": str(error),
                    "messages": [AIMessage(content="분석 요청 오류: " + str(error))],
                }

        result = await business.ainvoke(state)
        update = _business_update(state, result)
        merged = {**state, **update}
        merged["messages"] = add_messages(state.get("messages", []), update["messages"])
        missing = missing_comparisons(
            comparison_requirements(merged["messages"]), merged
        )
        # The native completion guard applies only to turns that used native tools.
        _, turn = _turn_messages(merged)
        native_names = {tool.name for tool in native_tools}
        used_native = any(
            isinstance(message, ToolMessage) and message.name in native_names
            for message in turn
        )
        if (
            not (used_native or merged.get("current_result_ids"))
            or not missing
            or merged.get("analysis_error")
        ):
            return update
        instruction = SystemMessage(
            id=str(uuid4()),
            content=f"Complete the missing TA-Lib interval/function pairs {missing}. "
            "Keep existing results, do not repeat failed calls and explain any remaining gaps.",
        )
        continued = await business.ainvoke(
            cast(
                InputAgentState,
                {**merged, "messages": [*merged["messages"], instruction]},
            )
        )
        continued["messages"] = [
            message for message in continued["messages"] if message.id != instruction.id
        ]
        missing = missing_comparisons(missing, {**merged, **continued})
        if missing:
            final = continued["messages"][-1]
            notice = "미계산 항목: " + ", ".join(
                f"{interval} {name}" for interval, name in missing
            )
            if isinstance(final, AIMessage) and not final.tool_calls:
                continued["messages"][-1] = final.model_copy(
                    update={"content": final.text + "\n\n" + notice}
                )
            else:
                continued["messages"].append(AIMessage(content=notice))
        return _business_update(state, continued)

    async def verify_sec(state, update):
        messages = add_messages(state.get("messages", []), update.get("messages", []))
        _, turn = _turn_messages({"messages": messages})
        if not any(
            isinstance(message, ToolMessage) and message.name in sec_tools
            for message in turn
        ):
            return update
        final = turn[-1]
        if not isinstance(final, AIMessage) or final.tool_calls:
            return update
        report = await build_verified_research_answer(turn, model)
        if final.text != report["report"]:
            delta = add_messages(
                update.get("messages", []),
                [final.model_copy(update={"content": report["report"]})],
            )
            update = {**update, "messages": delta}
        return {**update, "sec_report": report}

    async def analyze(state):
        return await verify_sec(state, await run_business(state))

    async def analyze_selected(state):
        result = _business_update(state, await analyze_canvas(state))
        return await verify_sec(state, result)

    async def present(state):
        try:
            evidence = {}
            if state.get("current_result_ids"):
                evidence["talib"] = build_presentation_context(state)
            if sec := _sec_evidence(state, sec_tools):
                evidence["sec"] = sec
            sec_report = state.get("sec_report") or {}
            if sec_report.get("financialVerification"):
                if not state.get("analysis_result") and not evidence.get("talib"):
                    program = await verified_financial_program(sec_report, validator)
                    return {"presentation": {"id": str(uuid4()), "program": program}}
                # Mixed turns keep the SEC figures in the verified Markdown message.

                evidence.pop("sec", None)
                state = {
                    **state,
                    "messages": [
                        message
                        for message in state["messages"]
                        if not isinstance(message, AIMessage)
                        or message.text != sec_report["report"]
                    ],
                }
            if state.get("analysis_result") or state.get("canvas_report_id"):
                report_id = state.get("canvas_report_id") or str(uuid4())
                return {
                    "canvas_report_id": report_id,
                    **await present_canvas(
                        {**state, "canvas_report_id": report_id},
                        additional_evidence=evidence,
                    ),
                }
            if not evidence:
                return {}
            question, _ = _turn_messages(state)
            presentation: OutputState = {
                "question": question,
                "answer": {"text": _answer(state)},
                "evidence": evidence,
                "host_evidence": False,
            }
            if talib := evidence.get("talib"):
                presentation["presentation_context"] = talib
            result = await output.ainvoke(presentation)
            return {"presentation": {"id": str(uuid4()), "program": result["program"]}}
        except Exception as error:  # noqa: BLE001 - preserve verified text when presentation fails
            logger.warning(
                "Unified chat presentation failed exception=%s", type(error).__name__
            )
            return {
                "messages": [
                    AIMessage(
                        content="시각화를 생성하지 못했습니다. 위 응답에서 결과를 확인할 수 있습니다."
                    )
                ]
            }

    async def finalize(state):
        question, _ = _turn_messages(state)
        answer = _answer(state)
        result = (
            await recommend(question, {"text": answer}, [], None, model)
            if question and answer
            else {
                "followUps": [],
                "followUpsStatus": "unavailable",
            }
        )
        return {**result, "canvas_context": None, "analysis_request": None}

    graph = StateGraph(UnifiedChatState, input_schema=UnifiedChatInput)
    for name, node in (
        ("prepare", prepare),
        ("analyze", analyze),
        ("analyze_selected", analyze_selected),
        ("explain_selected", explain_canvas),
        ("present", present),
        ("finalize", finalize),
    ):
        graph.add_node(name, node)
    graph.add_edge(START, "prepare")
    graph.add_conditional_edges(
        "prepare",
        lambda state: state["canvas_route"],
        {
            "business": "analyze",
            "analysis": "analyze_selected",
            "structured": "analyze_selected",
            "explain": "explain_selected",
            "invalid": "finalize",
        },
    )
    graph.add_edge("analyze", "present")
    graph.add_edge("analyze_selected", "present")
    graph.add_edge("explain_selected", "finalize")
    graph.add_edge("present", "finalize")
    graph.add_edge("finalize", END)
    return graph.compile(name=UNIFIED_CHAT_GRAPH_ID)


unified_chat_agent = build_unified_chat_agent()
