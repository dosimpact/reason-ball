"""Compose the filing tools and business agent for Unified Chat."""

from deepagents import create_deep_agent
from langchain_openai import ChatOpenAI

from domains.sec_modeling_agent.tools import build_sec_modeling_test_tools
from domains.sec_tools.tools import build_sec_tools

from .middleware.business_tools import build_business_middleware
from .prompts.system import SYSTEM
from .state import UnifiedBusinessState
from .tools.sec_evidence import build_sec_item_tool


def build_filing_tools(client, activity):
    return {
        tool.name: tool
        for tool in [
            *build_sec_modeling_test_tools(client, activity),
            *build_sec_tools(client, activity, include_arguments=True),
            build_sec_item_tool(client),
        ]
    }


def build_business(model, tools):
    middleware = build_business_middleware(tools)
    if isinstance(model, ChatOpenAI):
        model = model.model_copy(
            update={
                "model_kwargs": {**model.model_kwargs, "parallel_tool_calls": False}
            }
        )
    return create_deep_agent(
        model=model,
        tools=tools,
        middleware=middleware,
        state_schema=UnifiedBusinessState,
        system_prompt=SYSTEM,
        name="unified_chat_business",
    )
