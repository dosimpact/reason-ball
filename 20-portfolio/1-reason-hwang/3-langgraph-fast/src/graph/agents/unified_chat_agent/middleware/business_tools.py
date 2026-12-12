"""Filter model-visible tools and enforce the same access rules at dispatch."""

from langchain.agents.middleware import wrap_model_call, wrap_tool_call
from langchain_core.messages import ToolMessage

from ..policies.sec_authorization import sec_write_authorized


def build_business_middleware(tools):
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

    return [business_tools_only, enforce_business_tools]
