"""Graph identifiers that share a checkpoint and thread contract."""

RESEARCH_CANVAS_GRAPH_ID = "research_canvas_agent"
LEGACY_RESEARCH_CANVAS_GRAPH_ID = "desk_agent"
_RESEARCH_CANVAS_GRAPH_IDS = {RESEARCH_CANVAS_GRAPH_ID, LEGACY_RESEARCH_CANVAS_GRAPH_ID}


def same_graph(left: object, right: str) -> bool:
    return left == right or (
        isinstance(left, str)
        and left in _RESEARCH_CANVAS_GRAPH_IDS
        and right in _RESEARCH_CANVAS_GRAPH_IDS
    )
