"""SEC Intelligent UI LangGraph."""

from typing import TYPE_CHECKING

from .workflow import build_graph

if TYPE_CHECKING:
    from .workflow import chat_model

__all__ = ["build_graph", "chat_model"]


def __getattr__(name: str):
    # Failure replies resolve the configured model at request time.
    if name == "chat_model":
        from .workflow import chat_model

        return chat_model
    raise AttributeError(name)
