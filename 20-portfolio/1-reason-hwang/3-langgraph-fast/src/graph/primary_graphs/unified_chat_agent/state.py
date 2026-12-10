"""Native chat input and shared private calculation and report state."""

from typing import NotRequired

from deepagents.graph import DeepAgentState
from langgraph.graph import MessagesState

from graph.primary_graphs.talib_agent.state import AnalysisData
from graph.primary_graphs.technical_analysis_agent.state import TechnicalAnalysisData


class UnifiedChatInput(MessagesState):
    analysis_request: NotRequired[dict | None]


class UnifiedChatState(UnifiedChatInput, TechnicalAnalysisData, AnalysisData):
    sec_report: NotRequired[dict | None]


class UnifiedBusinessState(DeepAgentState, TechnicalAnalysisData, AnalysisData):
    pass
