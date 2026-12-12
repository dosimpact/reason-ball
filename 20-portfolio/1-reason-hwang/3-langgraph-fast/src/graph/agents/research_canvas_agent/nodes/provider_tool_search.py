"""Bind provider-hosted search only for the current research turn's eligible tools."""

from __future__ import annotations

import os

from langchain_core.messages import AIMessage
from openai import BadRequestError, PermissionDeniedError

from infrastructure.llm.ui_model import OAuthResponsesChatOpenAI


def _search_rejected(error: BadRequestError | PermissionDeniedError) -> bool:
    body = error.body if isinstance(error.body, dict) else {}
    if isinstance(body.get("error"), dict):
        body = body["error"]
    param = str(body.get("param") or "")
    unsupported_codes = {"unknown_parameter", "unsupported_parameter", "unsupported_value"}
    if param.endswith(".defer_loading") and body.get("code") in unsupported_codes:
        return True
    message = str(body.get("message") or error.message).casefold()
    mentions_search = any(value in message for value in ("tool_search", "defer_loading", "tool search"))
    return mentions_search and (
        any(value in message for value in (
            "unsupported", "not supported", "does not support", "unknown parameter",
            "not allowed", "not enabled", "not available", "unrecognized", "not permitted",
        ))
        or ("invalid value" in message and "supported values" in message)
    )


_SEARCH_BLOCKS = {"tool_search_call", "tool_search_output"}


def search_only_response(message) -> bool:
    return (
        isinstance(message, AIMessage)
        and not message.tool_calls
        and isinstance(message.content, list)
        and any(isinstance(block, dict) and block.get("type") in _SEARCH_BLOCKS for block in message.content)
        and not message.text.strip()
    )


def _without_search_outputs(messages):
    # A search output contains callable schemas. Remove discovery records when
    # switching to eager/finalization tools, but retain local calls and their results.
    history = []
    for message in messages:
        if isinstance(message, AIMessage) and isinstance(message.content, list):
            content = [
                block for block in message.content
                if not (isinstance(block, dict) and block.get("type") in _SEARCH_BLOCKS)
            ]
            if len(content) != len(message.content):
                if not content and not message.tool_calls:
                    continue
                message = message.model_copy(update={"content": content})
        history.append(message)
    return history


class ToolSearchRejected(Exception):
    """The next budgeted model call must use eager tool definitions."""


class ResearchToolSearch:
    def __init__(self, model):
        self.model = model
        self.enabled = (
            isinstance(model, OAuthResponsesChatOpenAI)
            and model.use_responses_api is True
            and model.model_name == "gpt-6.1-terra"
            and os.getenv("RESEARCH_CANVAS_PROVIDER_TOOL_SEARCH", "1") == "1"
        )
        self.used_search = False

    async def ainvoke(self, messages, available, deferred_names: set[str]):
        if self.enabled and any(item.name in deferred_names for item in available):
            # Several research tools are shared between requests. Attach transport
            # options to request-local copies only; ToolNode keeps the originals.
            tools = [
                item.model_copy(update={"extras": {**(item.extras or {}), "defer_loading": True}})
                if item.name in deferred_names else item
                for item in available
            ]
            try:
                self.used_search = True
                return await self.model.bind_tools([{"type": "tool_search"}, *tools]).ainvoke(messages)
            except (BadRequestError, PermissionDeniedError) as error:
                if not _search_rejected(error):
                    raise
                self.enabled = False
                raise ToolSearchRejected from error

        bound = self.model.bind_tools(available) if available else self.model
        return await bound.ainvoke(_without_search_outputs(messages) if self.used_search else messages)
