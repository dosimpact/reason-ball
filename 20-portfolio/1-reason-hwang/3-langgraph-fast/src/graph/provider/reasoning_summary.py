"""Capture OpenAI Responses summary text for the active canvas turn."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from time import monotonic

from openai import BadRequestError, PermissionDeniedError

MAX_REASONING_SUMMARY_CHARS = 12_000


class _SummaryResponse:
    def __init__(self, collector: ReasoningSummaryCollector):
        self.collector = collector
        self.parts: dict[tuple[int, int], str] = {}

    def text(self, output_index: int, summary_index: int, text: str, *, append: bool = False) -> None:
        if not self.collector.active or not isinstance(text, str) or not text:
            return
        key = output_index, summary_index
        prior = self.parts.get(key, "") if append else ""
        self.parts[key] = (prior + text)[:MAX_REASONING_SUMMARY_CHARS]

    def item(self, index: int, item) -> None:
        if item.type == "reasoning":
            for part_index, part in enumerate(item.summary or ()):
                if part.type == "summary_text":
                    self.text(index, part_index, part.text)

    def finish(self, response) -> None:
        for index, item in enumerate(response.output):
            self.item(index, item)
        self.collector.publish(force=True)

    def consume(self, event) -> None:
        if not self.collector.active:
            return
        match event.type:
            case "response.reasoning_summary_text.delta":
                self.text(event.output_index, event.summary_index, event.delta, append=True)
            case "response.reasoning_summary_text.done":
                self.text(event.output_index, event.summary_index, event.text)
            case "response.reasoning_summary_part.done":
                if event.part.type == "summary_text":
                    self.text(event.output_index, event.summary_index, event.part.text)
            case "response.output_item.done":
                self.item(event.output_index, event.item)
            case "response.completed" | "response.incomplete":
                self.finish(event.response)
                return
            case _:
                return
        self.collector.publish(force=event.type.endswith(".done"))


class _SummaryStream:
    def __init__(self, upstream, summary: _SummaryResponse):
        self._upstream = upstream
        self._summary = summary

    async def __aenter__(self):
        await self._upstream.__aenter__()
        return self

    async def __aexit__(self, *exc):
        return await self._upstream.__aexit__(*exc)

    async def __aiter__(self):
        async for event in self._upstream:
            self._summary.consume(event)
            yield event


class _SummaryResponses:
    """Observe SDK events while leaving model and tool handling to LangChain."""

    def __init__(self, upstream, collector: ReasoningSummaryCollector):
        self._upstream = upstream
        self._collector = collector

    async def create(self, **kwargs):
        response_summary = self._collector.start_response()
        try:
            upstream = await self._upstream.create(**kwargs)
        except (BadRequestError, PermissionDeniedError) as error:
            reasoning = kwargs.get("reasoning")
            if not isinstance(reasoning, dict) or "summary" not in reasoning or not _summary_rejected(error):
                raise
            remaining = {key: value for key, value in reasoning.items() if key != "summary"}
            if remaining:
                kwargs["reasoning"] = remaining
            else:
                kwargs.pop("reasoning")
            upstream = await self._upstream.create(**kwargs)
        if kwargs.get("stream"):
            return _SummaryStream(upstream, response_summary)
        response_summary.finish(upstream)
        return upstream

    def __getattr__(self, name: str):
        return getattr(self._upstream, name)


def _summary_rejected(error: BadRequestError | PermissionDeniedError) -> bool:
    body = error.body
    if isinstance(body, dict) and body.get("param") == "reasoning.summary":
        return True
    message = error.message.casefold()
    return (
        ("reasoning summary" in message or "reasoning summaries" in message)
        and any(word in message for word in ("not supported", "unsupported", "verify", "verified", "verification"))
    )


class ReasoningSummaryCollector:
    def __init__(self, emit: Callable[[str], None]):
        self.emit = emit
        self.active = True
        self._responses: list[_SummaryResponse] = []
        self._snapshot = ""
        self._last_emitted = 0.0

    def start_response(self) -> _SummaryResponse:
        response = _SummaryResponse(self)
        if self.active:
            self._responses.append(response)
        return response

    def observe(self, client) -> None:
        client.responses = _SummaryResponses(client.responses, self)

    def publish(self, *, force: bool = False) -> None:
        if not self.active:
            return
        now = monotonic()
        if not force and self._snapshot and now - self._last_emitted < 0.1:
            return
        paragraphs = (
            text.strip()
            for response in self._responses
            for _, text in sorted(response.parts.items())
            if text.strip()
        )
        snapshot = "\n\n".join(paragraphs)[:MAX_REASONING_SUMMARY_CHARS].rstrip()
        if snapshot and snapshot != self._snapshot:
            self._snapshot = snapshot
            self._last_emitted = now
            self.emit(snapshot)


_collector: ContextVar[ReasoningSummaryCollector | None] = ContextVar("responses_reasoning_summary", default=None)


def active_reasoning_summary_collector() -> ReasoningSummaryCollector | None:
    collector = _collector.get()
    return collector if collector is not None and collector.active else None


@contextmanager
def capture_reasoning_summaries(emit: Callable[[str], None]) -> Iterator[None]:
    collector = ReasoningSummaryCollector(emit)
    token = _collector.set(collector)
    try:
        yield
    finally:
        try:
            collector.publish(force=True)
        finally:
            collector.active = False
            _collector.reset(token)
