"""Common input for the agents that own a research canvas turn."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import ClassVar
from urllib.parse import urlsplit

from mcp.types import Tool


@dataclass(frozen=True)
class CanvasMcpEndpoint:
    url: str
    tool_schemas: list[Tool]
    server_name: ClassVar[str] = "research_canvas"

    def __post_init__(self):
        url = urlsplit(self.url)
        if (
            url.scheme != "http"
            or url.hostname != "127.0.0.1"
            or url.username is not None
        ):
            raise ValueError("Expected the turn-local research_canvas MCP server")


TextReceiver = Callable[[str], Awaitable[None]]


@dataclass(frozen=True)
class CanvasAgentRequest:
    prompt: str
    endpoint: CanvasMcpEndpoint
    timeout: float = 120
    on_text: TextReceiver | None = None


CanvasAgentRunner = Callable[[CanvasAgentRequest], Awaitable[str]]
