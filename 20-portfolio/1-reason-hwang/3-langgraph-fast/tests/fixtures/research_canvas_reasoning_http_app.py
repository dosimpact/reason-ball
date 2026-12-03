"""Exercise the real Canvas Responses adapter against repeatable SSE events."""

import asyncio
import json

from fastapi import HTTPException, Request
from fastapi.responses import StreamingResponse

from server.server import app

SUMMARY_FIRST = "실행 요청에서 비교할 기간을 확인했습니다."
SUMMARY_LAST = " 작업본에 답변을 기록하기 전에 확인 범위를 정리했습니다."
SUMMARY_AFTER_TOOL = "도구 결과에서 확인한 항목을 답변에 반영했습니다."
ANSWER = "검증용 답변입니다."
RAW_SENTINEL = "RAW_REASONING_MUST_NOT_BE_DISPLAYED"


@app.post("/v1/responses")
async def responses(request: Request):
    payload = await request.json()
    if payload.get("reasoning", {}).get("summary") != "auto" or not payload.get("stream"):
        raise HTTPException(422, "Expected the Responses summary opt-in and streaming.")

    user_content = next(item["content"] for item in reversed(payload["input"]) if item.get("role") == "user")
    if isinstance(user_content, list):
        user_content = "".join(part.get("text", "") for part in user_content)
    question = json.loads(user_content)["question"]
    has_summary = "요약 미제공 검증" not in question
    multiple_calls = "도구 사이 추론 순서 검증" in question
    after_tool = multiple_calls and any(item.get("type") == "function_call_output" for item in payload["input"])
    deltas = has_summary and "요약 완료 이벤트만 검증" not in question and not after_tool
    summary = SUMMARY_AFTER_TOOL if after_tool else SUMMARY_FIRST + SUMMARY_LAST
    reasoning = {"type": "reasoning", "id": "rs_fixture", "summary": []}
    message = {
        "type": "message", "id": "msg_fixture", "status": "completed", "role": "assistant",
        "content": [{"type": "output_text", "text": ANSWER, "annotations": []}],
    }
    response = {
        "id": "resp_fixture", "object": "response", "created_at": 1780000000,
        "model": payload["model"], "status": "in_progress", "output": [],
        "error": None, "incomplete_details": None, "instructions": None, "metadata": {},
        "parallel_tool_calls": True, "temperature": 1, "tool_choice": "auto", "tools": [],
        "top_p": 1, "usage": None,
    }

    async def stream():
        sequence = 0

        def event(kind, **data):
            nonlocal sequence
            sequence += 1
            body = json.dumps({"type": kind, "sequence_number": sequence, **data}, ensure_ascii=False)
            return f"event: {kind}\ndata: {body}\n\n"

        yield event("response.created", response=response)
        if deltas:
            yield event("response.output_item.added", item=reasoning, output_index=0)
            yield event("response.reasoning_summary_part.added", item_id=reasoning["id"],
                        output_index=0, summary_index=0, part={"type": "summary_text", "text": ""})
            yield event("response.reasoning_text.delta", item_id=reasoning["id"], output_index=0,
                        content_index=0, delta=RAW_SENTINEL)
            for piece in (SUMMARY_FIRST, SUMMARY_LAST):
                yield event("response.reasoning_summary_text.delta", item_id=reasoning["id"],
                            output_index=0, summary_index=0, delta=piece)
                await asyncio.sleep(0.5)
            yield event("response.reasoning_summary_text.done", item_id=reasoning["id"], output_index=0,
                        summary_index=0, text=summary)

        output_index = int(has_summary)
        if multiple_calls and not after_tool:
            call = {
                "type": "function_call", "id": "fc_fixture", "call_id": "call_fixture",
                "name": "list_fred_series", "arguments": "{}", "status": "completed",
            }
            yield event("response.output_item.added", output_index=output_index,
                        item={**call, "arguments": "", "status": "in_progress"})
            yield event("response.function_call_arguments.delta", item_id=call["id"], output_index=output_index,
                        delta=call["arguments"])
            yield event("response.output_item.done", output_index=output_index, item=call)
            final_item = call
        else:
            yield event("response.output_text.delta", item_id=message["id"], output_index=output_index,
                        content_index=0, delta=ANSWER)
            yield event("response.output_text.done", item_id=message["id"], output_index=output_index,
                        content_index=0, text=ANSWER)
            final_item = message
        output = [{**reasoning, "summary": [{"type": "summary_text", "text": summary}]}] if has_summary else []
        yield event("response.completed", response={**response, "status": "completed", "output": [*output, final_item]})

    return StreamingResponse(stream(), media_type="text/event-stream")
