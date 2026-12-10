"""Compatibility transport for SEC research through the unified chat graph."""
from __future__ import annotations

import asyncio
import json
from contextlib import aclosing
from typing import Literal, cast
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel, Field

from domains.sec_chat.conversation import ConversationMessage, ConversationRequest
from domains.sec_tools.research_answer import build_verified_research_answer
from graph.primary_graphs.sec_deep_agent.presentation import build_research_ui_graph
from graph.primary_graphs.unified_chat_agent.state import UnifiedChatInput
from graph.primary_graphs.unified_chat_agent.workflow import build_unified_chat_agent
from graph.primary_graphs.sec_intelligent_ui.workflow import chat_model
from server.sec_chat.activity_stream import activity_stream
from server.sec_chat.router import event

router = APIRouter(prefix='/api/sec-deep-agent', tags=['SEC Deep Agent'])


async def research(body, sink=None):
    messages = [HumanMessage(content=item.text) if item.role == 'user' else AIMessage(content=item.text) for item in body.history]
    messages.append(HumanMessage(content=body.message))
    graph = build_unified_chat_agent(activity=sink)
    result = await asyncio.wait_for(
        graph.ainvoke(cast(UnifiedChatInput, {'messages': messages}), {'recursion_limit': 80}),
        timeout=900,
    )
    return result.get('sec_report') or await build_verified_research_answer(result['messages'], chat_model())


@router.post('/research')
async def run_research(body: ConversationRequest, request: Request):
    if not body.message.strip() or body.threadId:
        raise HTTPException(422, 'Provide a message and optional history; this endpoint does not use SEC Chat threadId.')
    if 'text/event-stream' in request.headers.get('accept', ''):
        async def stream():
            yield event('RUN_STARTED')
            try:
                async with aclosing(activity_stream(lambda sink: research(body, sink))) as updates:
                    async for kind, payload in updates:
                        if kind == 'activity':
                            yield event('CUSTOM', name='sec.activity', value=payload)
                        elif kind == 'heartbeat':
                            yield ': heartbeat\n\n'
                        elif kind == 'result':
                            yield event('CUSTOM', name='sec.report', value=payload)
                yield event('RUN_FINISHED')
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - sanitized SSE boundary
                yield event('RUN_ERROR', code='SEC_DEEP_AGENT_FAILED', message='SEC 리서치를 완료하지 못했습니다.')
        return StreamingResponse(stream(), media_type='text/event-stream')
    try:
        return await research(body)
    except Exception as error:
        raise HTTPException(502, 'SEC 리서치를 완료하지 못했습니다.') from error


class ChatMessage(BaseModel):
    role: Literal['user', 'assistant', 'tool', 'system']
    content: str | None = Field(default=None, max_length=60000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=200)
    threadId: str = Field(max_length=200)
    runId: str = Field(max_length=200)


@router.post('/chat')
async def chat(body: ChatRequest):
    """OpenUI's native AG-UI transport, sharing the independent research graph."""
    conversation = [m for m in body.messages if m.role in ('user', 'assistant') and m.content]
    last_content = conversation[-1].content if conversation else None
    if (not conversation or conversation[-1].role != 'user'
            or not last_content or not last_content.strip() or len(last_content) > 4000):
        raise HTTPException(422, 'The last conversational message must be a user message.')
    request = ConversationRequest(message=cast(str, conversation[-1].content),
        history=[ConversationMessage(role=cast(Literal['user', 'assistant'], m.role),
                                     text=cast(str, m.content)[:4000]) for m in conversation[-13:-1]])

    async def execute(sink):
        result = await build_research_ui_graph(research, chat_model(), activity=sink).ainvoke({"request": request})
        return result["program"]

    async def stream():
        yield event('RUN_STARTED', threadId=body.threadId, runId=body.runId)
        try:
            async with aclosing(activity_stream(execute)) as updates:
                async for kind, payload in updates:
                    if kind == 'heartbeat':
                        yield ': heartbeat\n\n'
                    elif kind == 'activity':
                        payload = cast(dict, payload)
                        identity = payload['id']
                        if payload['status'] == 'running':
                            yield event('TOOL_CALL_START', toolCallId=identity, toolCallName=payload['label'].split(' · ')[-1])
                            yield event('TOOL_CALL_ARGS', toolCallId=identity, delta=json.dumps(payload.get('arguments', {}), ensure_ascii=False))
                            yield event('TOOL_CALL_END', toolCallId=identity)
                        else:
                            yield event('TOOL_CALL_RESULT', messageId=uuid4().hex, toolCallId=identity, role='tool', isError=payload['status'] != 'completed',
                                content=json.dumps({'status': payload['status'], 'error': payload['status'] != 'completed'}))
                    elif kind == 'result':
                        identity = uuid4().hex
                        yield event('TEXT_MESSAGE_START', messageId=identity, role='assistant')
                        yield event('TEXT_MESSAGE_CONTENT', messageId=identity, delta=payload)
                        yield event('TEXT_MESSAGE_END', messageId=identity)
            yield event('RUN_FINISHED', threadId=body.threadId, runId=body.runId)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - sanitized SSE boundary
            yield event('RUN_ERROR', code='SEC_ADMIN_FAILED', message='SEC 도구 실행 또는 응답 구성을 완료하지 못했습니다. 다시 시도해 주세요.')
    return StreamingResponse(stream(), media_type='text/event-stream', headers={'Cache-Control': 'no-cache'})
