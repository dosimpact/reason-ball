"""Public graph input and checkpoint state for the Research Canvas."""

from __future__ import annotations

from langgraph.graph import MessagesState
from typing_extensions import TypedDict

from .schemas import LegacyWorkbook


class ResearchCanvasInput(TypedDict, total=False):
    workbook: LegacyWorkbook | None
    supportsExtendedCharts: bool | None
    question: str | None
    skillIds: list[str] | None
    ticker: str | None
    program: str | None
    state: dict | None
    blocks: list[dict] | None
    quote: dict | None
    canvas: list[dict] | None
    selectedIds: list[str] | None
    contextMode: str | None
    history: list[dict] | None
    expectedRevision: int | None
    turnId: str | None


class ResearchCanvasState(MessagesState, ResearchCanvasInput, total=False):
    turnMetadata: dict[str, dict]
    result: dict | None
    canvasDocument: dict
    canvasRevision: int
