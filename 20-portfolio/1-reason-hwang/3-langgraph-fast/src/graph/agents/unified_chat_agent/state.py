"""Native chat input and shared private calculation and report state."""

from typing import NotRequired

from deepagents.graph import DeepAgentState
from langgraph.graph import MessagesState

from graph.shared.state.talib import AnalysisData
from graph.shared.state.technical_analysis import TechnicalAnalysisData


class UnifiedChatInput(MessagesState):
    analysis_request: NotRequired[dict | None]


class UnifiedChatState(UnifiedChatInput, TechnicalAnalysisData, AnalysisData):
    sec_report: NotRequired[dict | None]


class UnifiedBusinessState(DeepAgentState, TechnicalAnalysisData, AnalysisData):
    pass
