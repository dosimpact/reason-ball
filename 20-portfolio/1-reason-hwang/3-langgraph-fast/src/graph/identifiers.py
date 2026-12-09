"""Graph identifiers that share a checkpoint and thread contract."""

RESEARCH_CANVAS_GRAPH_ID = "research_canvas_agent"
LEGACY_RESEARCH_CANVAS_GRAPH_ID = "desk_agent"
LEGACY_RESEARCH_CANVAS_TURN_NODE = "build_desk"
RESEARCH_CANVAS_PREPARE_NODE = "prepare_turn"
LEGACY_RESEARCH_CANVAS_EXECUTE_NODE = "execute_turn"
RESEARCH_CANVAS_COMMIT_NODE = "commit_turn"
_RESEARCH_CANVAS_GRAPH_IDS = {RESEARCH_CANVAS_GRAPH_ID, LEGACY_RESEARCH_CANVAS_GRAPH_ID}


def same_graph(left: object, right: str) -> bool:
    return left == right or (
        isinstance(left, str)
        and left in _RESEARCH_CANVAS_GRAPH_IDS
        and right in _RESEARCH_CANVAS_GRAPH_IDS
    )
