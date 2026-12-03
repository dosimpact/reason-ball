"""Public graph input and checkpoint state for the Research Canvas."""

from __future__ import annotations

from typing import TypedDict

from .schemas import LegacyWorkbook


class ResearchCanvasInput(TypedDict, total=False):
    workbook: LegacyWorkbook | None
    supportsExtendedCharts: bool | None
    question: str | None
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


class ResearchCanvasState(ResearchCanvasInput, total=False):
    result: dict | None
    canvasDocument: dict
    canvasRevision: int
