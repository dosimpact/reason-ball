"""Saved report, selected element and presentation state."""

from typing import NotRequired

from typing_extensions import TypedDict


class CanvasData(TypedDict):
    canvas_context: NotRequired[dict | None]
    canvas_reports: NotRequired[dict]
    canvas_route: NotRequired[str]
    canvas_report_id: NotRequired[str | None]
