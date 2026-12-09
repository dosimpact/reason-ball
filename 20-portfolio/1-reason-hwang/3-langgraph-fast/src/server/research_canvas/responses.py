"""Project the previous Research Canvas response shape at the HTTP boundary."""

from contextlib import contextmanager

from graph.primary_graphs.research_canvas_agent.conversation import (
    managed_result_receiver,
    project_conversation,
)


def draft_response(values: dict) -> dict | None:
    document = values.get("canvasDocument")
    if document is None:
        return None
    return {**document, "conversation": project_conversation(values)}


_PRIVATE_CANVAS_CHANNELS = {"pendingCanvasTurn", "canvasTurnRuntime"}


def public_graph_values(values):
    if isinstance(values, dict) and _PRIVATE_CANVAS_CHANNELS & values.keys():
        return {key: value for key, value in values.items() if key not in _PRIVATE_CANVAS_CHANNELS}
    return values


def public_graph_diagnostics(value):
    if isinstance(value, dict):
        return {key: public_graph_diagnostics(item) for key, item in public_graph_values(value).items()}
    if isinstance(value, (list, tuple)):
        return [public_graph_diagnostics(item) for item in value]
    return value


def canvas_run_response(values):
    values = public_graph_values(values)
    if not isinstance(values, dict):
        return values
    document = draft_response(values)
    if document is None:
        return values
    response = {
        key: value for key, value in values.items()
        if key not in {"messages", "turnMetadata"}
    }
    response["canvasDocument"] = document
    if response.get("result") and response.get("question") is None and document["conversation"]:
        response["question"] = document["conversation"][-1]["question"]
    return response


@contextmanager
def capture_canvas_result(enabled):
    results = []
    if not enabled:
        yield results
        return
    token = managed_result_receiver.set(results.append)
    try:
        yield results
    finally:
        managed_result_receiver.reset(token)


def with_canvas_result(values, results):
    if results:
        return {**values, "result": results[-1]}
    return values
