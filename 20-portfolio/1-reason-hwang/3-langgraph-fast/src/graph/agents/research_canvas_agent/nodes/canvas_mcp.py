"""Expose exactly one research turn's guarded LangGraph tools to a local ACP session."""

from __future__ import annotations

import asyncio
import logging
import secrets
import socket
from contextlib import asynccontextmanager, contextmanager
from uuid import uuid4

import jsonschema
import uvicorn
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.runtime import Runtime
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import ValidationError
from starlette.responses import Response

from infrastructure.llm.canvas_runtime import CanvasMcpEndpoint

from .research_loop import (
    ResearchLoopContext,
    ResearchLoopState,
    run_tools,
    validate_todos,
)


class _TurnTools:
    def __init__(self, context: ResearchLoopContext, state: ResearchLoopState):
        self.runtime = Runtime(context=context)
        self.state = state.copy()
        # The guard tracks read limits, observations, todos and staged edits in call order.
        self.lock = asyncio.Lock()

    def available(self):
        context = self.runtime.context
        return context.guard.available_tools(
            context.tools, self.state.get("messages", []), self.state.get("todos", [])
        )

    async def list_tools(self) -> list[types.Tool]:
        async with self.lock:
            definitions = []
            for tool in self.available():
                schema = tool.tool_call_schema
                definitions.append(
                    types.Tool(
                        name=tool.name,
                        description=tool.description,
                        inputSchema=schema
                        if isinstance(schema, dict)
                        else schema.model_json_schema(),
                    )
                )
            return definitions

    async def call_tool(self, name: str, arguments: dict) -> types.CallToolResult:
        async with self.lock:
            selected = next(
                (tool for tool in self.available() if tool.name == name), None
            )
            if selected is None:
                raise ValueError("Tool unavailable for this research turn")
            # Validate the public schema before dispatch, retaining actionable union/field
            # locations for the agent. The SDK's generic oneOf error omits those paths.
            schema = selected.tool_call_schema
            try:
                if isinstance(schema, dict):
                    jsonschema.validate(arguments, schema)
                else:
                    schema.model_validate(arguments)
            except ValidationError as error:
                details = [
                    f"{'.'.join(map(str, item['loc']))}: {item['msg']}"
                    for item in error.errors(include_input=False, include_url=False)[:8]
                ]
                logging.getLogger(__name__).info(
                    "Invalid MCP arguments for %s (%s)",
                    name,
                    ", ".join(item["type"] for item in error.errors()[:8]),
                )
                raise ValueError("Invalid arguments: " + "; ".join(details)) from None
            call_id = uuid4().hex
            message = AIMessage(
                content="",
                tool_calls=[{"id": call_id, "name": name, "args": arguments}],
            )
            state: ResearchLoopState = {
                **self.state,
                "messages": [*self.state.get("messages", []), message],
            }
            state["todo_errors"] = validate_todos(state, self.runtime)["todo_errors"]
            updates = await run_tools(state, self.runtime)
            self.state["messages"] = updates["messages"]
            self.state["todos"] = updates["todos"]
            result = self.state.get("messages", [])[-1]
            if not isinstance(result, ToolMessage) or result.tool_call_id != call_id:
                raise RuntimeError("Canvas tool returned no matching result")
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=result.text)],
                isError=result.status == "error",
            )


class _TurnServer(uvicorn.Server):
    # The owning FastAPI / LangGraph process keeps its own signal handlers.
    @contextmanager
    def capture_signals(self):
        yield


@asynccontextmanager
async def open_canvas_mcp(context: ResearchLoopContext, state: ResearchLoopState):
    """Serve the existing ToolNode and observation store for the lifetime of this turn."""
    tools = _TurnTools(context, state)
    mcp = Server("research_canvas")
    mcp.list_tools()(tools.list_tools)
    mcp.call_tool(validate_input=False)(tools.call_tool)
    path = "/mcp/" + secrets.token_urlsafe(32)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        host = f"127.0.0.1:{listener.getsockname()[1]}"
        manager = StreamableHTTPSessionManager(
            mcp,
            stateless=True,
            json_response=True,
            security_settings=TransportSecuritySettings(
                enable_dns_rebinding_protection=True,
                allowed_hosts=[host],
                allowed_origins=[f"http://{host}"],
            ),
        )

        async def app(scope, receive, send):
            if scope["path"] != path:
                await Response(status_code=404)(scope, receive, send)
                return
            await manager.handle_request(scope, receive, send)

        server = _TurnServer(
            uvicorn.Config(
                app,
                lifespan="off",
                access_log=False,
                log_config=None,
                ws="none",
                timeout_graceful_shutdown=1,
            )
        )

        async def serve():
            async with manager.run():
                await server.serve(sockets=[listener])

        serving = asyncio.create_task(serve())
        try:
            while not server.started:
                if serving.done():
                    await serving
                    raise RuntimeError("Canvas MCP server stopped during startup")
                await asyncio.sleep(0.01)
            yield CanvasMcpEndpoint(
                url=f"http://{host}{path}", tool_schemas=await tools.list_tools()
            )
        finally:
            server.should_exit = True
            await serving
