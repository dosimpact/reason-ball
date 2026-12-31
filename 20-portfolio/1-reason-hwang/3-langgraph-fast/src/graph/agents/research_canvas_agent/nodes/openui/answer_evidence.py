"""Bound the declared Canvas content and current connector results used for answers."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from .program import NAME, literal, tokens

EvidenceTool = Literal[
    "research_canvas_kospi_mdd",
    "research_canvas_commodity_prices",
    "research_canvas_positions",
    "research_canvas_volume_profile",
    "research_canvas_valuation",
    "research_canvas_sec",
    "research_canvas_fred",
    "research_canvas_fred_monthly_comparison",
    "research_canvas_derived_series",
    "technical_analysis_chart",
]
_QUERY_TOOL = re.compile(r"""^\w+\s*=\s*Query\s*\(\s*(["'])([\w_]+)\1""")
_SOURCE_URL = re.compile(r'https://[^\s"\')<>\\]+')
_STATE = re.compile(rf"\${NAME}")


class CanvasQueryEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool: EvidenceTool
    data: dict[str, JsonValue] = Field(max_length=24)

    @model_validator(mode="after")
    def bounded_payload(self) -> CanvasQueryEvidence:
        if len(literal(self.data)) > 16_000:
            raise ValueError("Canvas query evidence exceeds its size budget.")
        return self


def displayed_evidence(
    declarations: dict[str, str], evidence: list[CanvasQueryEvidence], budget: int
) -> tuple[list[dict], int]:
    # A client cannot attach a connector result to an unrelated selected declaration.
    declared_tools = {
        match.group(2)
        for declaration in declarations.values()
        for match in _QUERY_TOOL.finditer(declaration)
    }
    kept = []
    for entry in evidence:
        size = len(literal(entry.data))
        if entry.tool in declared_tools and size <= budget:
            kept.append(entry.model_dump())
            budget -= size
    return kept, budget


def bounded_program(declarations: dict[str, str], fallback: str | None) -> str:
    if not declarations:
        return (fallback or "")[:4000]
    remaining = 10_000
    excerpts = []
    for full in declarations.values():
        if remaining <= 24:
            break
        # Keep an oversized dataset from crowding out calculation and source declarations.
        excerpt = full[: min(4000, remaining - 20)]
        if len(excerpt) < len(full):
            excerpt += " [excerpt]"
        excerpts.append(excerpt)
        remaining -= len(excerpt) + 1
    return "\n".join(excerpts)


def source_links(declarations: dict[str, str], parent: str | None = None) -> list[str]:
    candidate_text = "\n".join([*declarations.values(), parent or ""])
    urls = (url for url in _SOURCE_URL.findall(candidate_text) if len(url) <= 500)
    return list(dict.fromkeys(urls))[:10]


def related_state(declarations: dict[str, str], state: dict) -> dict:
    refs = set(_STATE.findall(tokens("\n".join(declarations.values()))))
    entries = [(name, value) for name, value in state.items() if name in refs][:24]
    return {
        name: value[:256] if isinstance(value, str) else value
        for name, value in entries
    }
