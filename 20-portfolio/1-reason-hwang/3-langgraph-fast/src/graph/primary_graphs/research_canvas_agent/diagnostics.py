"""Correlate Research Canvas failures without logging request or model content."""

import logging
import re
from contextvars import ContextVar

from langgraph.config import get_config

logger = logging.getLogger(__name__)
tool_call_id: ContextVar[str | None] = ContextVar("research_canvas_tool_call_id", default=None)
_LOG_ID = re.compile(r"[A-Za-z0-9_.:-]{1,120}")


def log_failure(event: str, **details: str | int | None) -> None:
    try:
        config = get_config()
    except RuntimeError:
        config = {}
    fields = {
        "run_id": (config.get("metadata") or {}).get("run_id"),
        "thread_id": (config.get("configurable") or {}).get("thread_id"),
        "tool_call_id": tool_call_id.get(),
        **details,
    }
    safe_fields = " ".join(
        f"{name}={value}" for name, value in fields.items()
        if value is not None and _LOG_ID.fullmatch(str(value))
    )
    logger.warning("Research Canvas %s %s", event, safe_fields)
