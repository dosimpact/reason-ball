"""Native chat input and shared private calculation and report state."""

from typing import NotRequired

from deepagents.graph import DeepAgentState
from langgraph.graph import MessagesState

from graph.primary_graphs.talib_agent.state import AnalysisData
from graph.primary_graphs.technical_analysis_agent.state import TechnicalAnalysisData
from graph.primary_graphs.technical_analysis_canvas_agent.state import CanvasData


class UnifiedChatInput(MessagesState):
    analysis_request: NotRequired[dict | None]
    canvas_context: NotRequired[dict | None]


class UnifiedChatState(
    UnifiedChatInput, TechnicalAnalysisData, CanvasData, AnalysisData
):
    sec_report: NotRequired[dict | None]


class UnifiedBusinessState(
    DeepAgentState, TechnicalAnalysisData, CanvasData, AnalysisData
):
    pass
