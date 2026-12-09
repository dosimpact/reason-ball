"""Public graph input and checkpoint state for the Research Canvas."""

from __future__ import annotations

from typing import Annotated, Any

from langgraph.channels import UntrackedValue
from langgraph.graph import MessagesState
from typing_extensions import TypedDict

from .schemas import LegacyWorkbook
from .tools.editing.layout_operations import CanvasOperation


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


class ResearchCanvasOutput(MessagesState, ResearchCanvasInput, total=False):
    turnMetadata: dict[str, dict]
    result: dict | None
    canvasDocument: dict
    canvasRevision: int


class PendingCanvasTurn(TypedDict):
    update: dict
    staged: dict | None
    connected: bool
    layout: bool
    operation: CanvasOperation | None
    question: str
    selectedIds: list[str]
    activities: list[dict]


class ResearchCanvasState(ResearchCanvasOutput, total=False):
    pendingCanvasTurn: PendingCanvasTurn | None
    canvasTurnRuntime: Annotated[Any, UntrackedValue(object)]
