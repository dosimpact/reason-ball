"""Graph identifiers that share a checkpoint and thread contract."""

UNIFIED_CHAT_GRAPH_ID = "unified_chat_agent"
RESEARCH_CANVAS_GRAPH_ID = "research_canvas_agent"
LEGACY_RESEARCH_CANVAS_GRAPH_ID = "desk_agent"
LEGACY_RESEARCH_CANVAS_TURN_NODE = "build_desk"
RESEARCH_CANVAS_PREPARE_NODE = "prepare_turn"
LEGACY_RESEARCH_CANVAS_EXECUTE_NODE = "execute_turn"
RESEARCH_CANVAS_COMMIT_NODE = "commit_turn"
_RESEARCH_CANVAS_GRAPH_IDS = {RESEARCH_CANVAS_GRAPH_ID, LEGACY_RESEARCH_CANVAS_GRAPH_ID}

LEGACY_CHAT_GRAPH_IDS = frozenset({
    "technical_analysis_agent", "technical_analysis_canvas_agent",
    "talib_agent", "sec_deep_agent", "sec_modeling_agent",
})


def canonical_chat_graph(graph_id: str) -> str:
    return UNIFIED_CHAT_GRAPH_ID if graph_id in LEGACY_CHAT_GRAPH_IDS else graph_id


def same_graph(left: object, right: str) -> bool:
    if not isinstance(left, str):
        return False
    return canonical_chat_graph(left) == canonical_chat_graph(right) or (
        left in _RESEARCH_CANVAS_GRAPH_IDS and right in _RESEARCH_CANVAS_GRAPH_IDS
    )
