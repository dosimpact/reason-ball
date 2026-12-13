"""Expose chat contracts without constructing the agent on a state import."""

from typing import TYPE_CHECKING

from .state import UnifiedChatInput

if TYPE_CHECKING:
    from .workflow import build_unified_chat_agent

__all__ = ["UnifiedChatInput", "build_unified_chat_agent"]


def __getattr__(name: str):
    if name == "build_unified_chat_agent":
        from .workflow import build_unified_chat_agent

        return build_unified_chat_agent
    raise AttributeError(name)
