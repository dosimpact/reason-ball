"""Timing boundaries for the benchmark worker's pinned Toolkit pipeline."""

import json
from contextlib import ExitStack, contextmanager
from functools import wraps
from threading import Lock
from time import monotonic_ns
from unittest.mock import patch

PHASES = (
    "chunking",
    "statements",
    "entitiesAndValidation",
    "topicScoring",
    "embeddingAndIndex",
    "validationAndPublication",
)


class PhaseSpans(list):
    def __init__(self, path):
        super().__init__()
        self.path = path
        self.lock = Lock()

    def append(self, span):
        with self.lock:
            super().append(span)
            with self.path.open("a") as stream:
                stream.write(json.dumps(span) + "\n")


@contextmanager
def model2_phase_spans(spans):
    from graphrag_toolkit.lexical_graph.indexing.build import build_pipeline
    from graphrag_toolkit.lexical_graph.indexing.extract.llm_proposition_extractor import (
        LLMPropositionExtractor,
    )
    from graphrag_toolkit.lexical_graph.indexing.extract.topic_extractor import (
        TopicExtractor,
    )

    from domains.sec_modeling import model2, model2_topics
    from domains.sec_modeling.store import GraphStore

    @contextmanager
    def record(phase):
        start = monotonic_ns()
        try:
            yield
        finally:
            spans.append((phase, start, monotonic_ns()))

    def instrument(target, name, phase, mode="sync"):
        original = getattr(target, name)

        @wraps(original)
        def synchronous(*args, **kwargs):
            with record(phase):
                return original(*args, **kwargs)

        @wraps(original)
        async def asynchronous(*args, **kwargs):
            with record(phase):
                return await original(*args, **kwargs)

        @wraps(original)
        def generator(*args, **kwargs):
            with record(phase):
                yield from original(*args, **kwargs)

        return patch.object(
            target,
            name,
            {
                "sync": synchronous,
                "async": asynchronous,
                "generator": generator,
            }[mode],
        )

    with ExitStack() as stack:
        for target, name, phase, *mode in (
            (model2, "model2_chunks", "chunking"),
            (LLMPropositionExtractor, "aextract", "statements", "async"),
            (TopicExtractor, "aextract", "entitiesAndValidation", "async"),
            (model2_topics, "validated_collection", "entitiesAndValidation"),
            (model2_topics, "retry_topic_extraction", "entitiesAndValidation"),
            (model2_topics, "classify_propositions", "topicScoring"),
            (model2_topics, "regroup_topics", "topicScoring"),
            (build_pipeline.BuildPipeline, "_to_node_batches", "embeddingAndIndex"),
            (build_pipeline, "run_pipeline", "embeddingAndIndex", "generator"),
            (GraphStore, "publish", "validationAndPublication"),
        ):
            stack.enter_context(instrument(target, name, phase, *mode))
        yield


def phase_timings(spans):
    summary = {}
    for phase in PHASES:
        intervals = sorted((start, end) for key, start, end in spans if key == phase)
        wall = 0
        previous_end = 0
        for start, end in intervals:
            wall += max(0, end - max(start, previous_end))
            previous_end = max(previous_end, end)
        summary[phase] = {
            "elapsedSeconds": round(wall / 1_000_000_000, 6) if intervals else None,
            "observedSpans": len(intervals),
        }
    return summary
