import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from openai import AsyncOpenAI

from graph.provider.reasoning_summary import (
    MAX_REASONING_SUMMARY_CHARS,
    active_reasoning_summary_collector,
    capture_reasoning_summaries,
)
from graph.provider.ui_model import ModelSettings


def event(kind, **fields):
    return {"type": kind, "sequence_number": 0, **fields}


@pytest.mark.parametrize(
    ("provider", "model_name", "responses", "summary"),
    [
        ("oauth-proxy", "gpt-6.1-terra", True, True),
        ("openai", "gpt-6.2-astra", True, True),
        ("openai", "gpt-5.5", True, True),
        ("openai", "o4-mini", True, True),
        ("openai", "gpt-4.1-mini", False, False),
        ("openai", "gpt-5-chat-latest", False, False),
        ("openai", "o1-mini", False, False),
    ],
)
def test_summary_is_scoped_to_supported_canvas_models(provider, model_name, responses, summary):
    settings = ModelSettings(provider, model_name, "http://127.0.0.1:18741/v1", "test-key")
    normal = settings.build()._get_request_payload("question")
    with capture_reasoning_summaries(lambda _: None):
        requested = settings.build()._get_request_payload("question")
    assert "reasoning" not in normal
    assert ("input" in requested) == responses
    expected_reasoning = {"summary": "auto"} if summary else None
    if summary and provider == "oauth-proxy":
        expected_reasoning["effort"] = "medium"
    assert requested.get("reasoning") == expected_reasoning


@pytest.mark.asyncio
@pytest.mark.parametrize("reject_summary", [False, True])
async def test_sdk_stream_reports_official_deltas_and_final_summary_only(reject_summary):
    updates = []
    previous_requests = []
    reasoning_item = {
        "id": "rs_test", "type": "reasoning", "status": "completed",
        "content": [{"type": "reasoning_text", "text": "PRIVATE_ITEM"}],
        "encrypted_content": "PRIVATE_ENCRYPTED",
        "summary": [{"type": "summary_text", "text": "Checked the period."}],
    }
    completed = {
        "id": "resp_test", "object": "response", "created_at": 0, "status": "completed",
        "model": "o4-mini", "parallel_tool_calls": True, "tools": [], "tool_choice": "auto",
        "output": [
            reasoning_item,
            {
                "id": "rs_final", "type": "reasoning", "status": "completed",
                "summary": [{"type": "summary_text", "text": "Verified the source."}],
            },
            {
                "id": "msg_test", "type": "message", "role": "assistant", "status": "completed",
                "content": [{"type": "output_text", "text": "Final answer.", "annotations": []}],
            },
        ],
    }
    index = {"output_index": 0, "summary_index": 0, "item_id": "rs_test"}
    stream = [
        event("response.reasoning_summary_text.delta", **index, delta="Checked"),
        event("response.reasoning_text.delta", item_id="rs_test", output_index=0, content_index=0, delta="PRIVATE_DELTA"),
        event("response.reasoning_summary_text.done", **index, text="Checked the period."),
        event("response.output_item.done", output_index=0, item=reasoning_item),
        event("response.output_text.delta", item_id="msg_test", output_index=2, content_index=0, delta="Final answer."),
        event("response.completed", response=completed),
    ]

    async def handle(request):
        assert request.url.path == "/v1/responses"
        reasoning = json.loads(request.content).get("reasoning")
        previous_requests.append(reasoning)
        if reject_summary and reasoning == {"summary": "auto"}:
            return httpx.Response(403, json={"error": {"message": "Verify organization to use reasoning summaries"}})
        if reject_summary:
            assert reasoning is None
            message = completed["output"][-1]
            events = [stream[-2], event("response.completed", response={**completed, "output": [message]})]
        else:
            assert reasoning == {"summary": "auto"}
            events = stream
        sse = "".join(f"data: {json.dumps(item)}\n\n" for item in events)
        return httpx.Response(200, content=sse, headers={"content-type": "text/event-stream"})

    transport = httpx.MockTransport(handle)
    async with AsyncOpenAI(
        api_key="test-key", base_url="http://127.0.0.1:18741/v1",
        http_client=httpx.AsyncClient(transport=transport),
    ) as client:
        with capture_reasoning_summaries(updates.append):
            model = ModelSettings("openai", "o4-mini", str(client.base_url), "test-key").build()
            active_reasoning_summary_collector().observe(client)
            model.root_async_client = client
            result = await model.ainvoke("question")

    assert result.text == "Final answer."
    assert previous_requests == ([{"summary": "auto"}, None] if reject_summary else [{"summary": "auto"}])
    assert updates == ([] if reject_summary else [
        "Checked",
        "Checked the period.",
        "Checked the period.\n\nVerified the source.",
    ])


@pytest.mark.asyncio
async def test_parallel_scopes_order_and_bound_summaries_and_discard_late_events():
    results = [[], []]

    async def capture(index):
        with capture_reasoning_summaries(results[index].append):
            collector = active_reasoning_summary_collector()
            first = collector.start_response()
            later = collector.start_response()
            await asyncio.sleep(0)
            later.consume(SimpleNamespace(type="response.reasoning_summary_text.done", output_index=0,
                                          summary_index=0, text=str(index) * MAX_REASONING_SUMMARY_CHARS))
            first.consume(SimpleNamespace(type="response.reasoning_summary_text.done", output_index=0,
                                          summary_index=0, text=f"request {index}"))
        later.consume(SimpleNamespace(type="response.reasoning_summary_text.done", output_index=0,
                                      summary_index=0, text="LATE"))

    await asyncio.gather(capture(0), capture(1))

    for index, output in enumerate(results):
        assert len(output) == 2
        assert output[-1].startswith(f"request {index}\n\n")
        assert len(output[-1]) == MAX_REASONING_SUMMARY_CHARS
        assert "LATE" not in output[-1]
