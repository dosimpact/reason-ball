"use client";

import { graphOption } from "../api/chatGraphApi";
import { InlineAnalysis } from "./InlineAnalysis";
import { GraphTestResult } from "./GraphTestResult";
import { GraphTestInput } from "./GraphTestInput";
import { Button } from "@/shared/ui/button";
import { ChatLayout } from "./ChatLayout";
import { unifiedChatStarters } from "./DeepAgentStarters";
import { inlineAnalysisStarterGroups } from "../model/technicalAnalysisStarters";
import { generalStarterGroups, secModelingStarterGroups, secResearchStarterGroups } from "../model/chatStarters";
import { talibStarterGroups } from "../model/talibStarters";
import { projectNativeToolMessages } from "../model/nativeToolMessages";
import { GraphSelector } from "./GraphSelector";
import { AgentConversation, ChatNotice, ConversationText } from "@/shared/ui/agent-conversation";
import { OutputView } from "@/shared/ui/intelligent-ui";
import { unifiedChatGraphId } from "../model/chatGraphs";
import { useChat } from "../model/context/useChat";

export function ChatPage() {
  const { fixedGraphId, runtime, runNotice, error, messages, resetThread, cancelRun, sendMessage, status, graphId, graphs, selectGraph, history, historyLoading, historyError, refreshHistory, openThread, threadId, conversationVersion, runGraph, graphResult, graphDiscoveryLoading, graphDiscoveryError, reloadGraphs } = useChat();
  const unifiedMode = graphId === unifiedChatGraphId;
  const connecting = Boolean(fixedGraphId && graphDiscoveryLoading);
  const busy = connecting || status === "streaming" || status === "creating_thread" || status === "loading_history";
  const selected = graphs.find(graph => graph.id === graphId);
  const jsonMode = selected?.mode === "json";
  const discoveryNotice = graphDiscoveryError ?? selected?.schemaError;
  const starterGroups = graphId === "talib_agent" ? talibStarterGroups
    : (graphId === "technical_analysis_agent" || graphId === "technical_analysis_canvas_agent") ? inlineAnalysisStarterGroups
    : graphId === "sec_modeling_agent" ? secModelingStarterGroups
    : graphId === "sec_deep_agent" ? secResearchStarterGroups
    : generalStarterGroups;
  const nativeProjection = projectNativeToolMessages(messages);
  const conversationMessages = jsonMode ? graphResult === undefined ? [] : [{ id: "graph-test-result", role: "assistant" as const, content: "실행 결과", view: <GraphTestResult result={graphResult} /> }] : messages.map((message, index) => ({
    id: message.id, role: message.role === "user" ? "user" as const : "assistant" as const,
    content: message.content,
    view: <div>{message.content && <ConversationText text={message.content} />}{message.program && (graphId === "technical_analysis_agent" ? <InlineAnalysis program={message.program} active={!busy && index === messages.length - 1} /> : <OutputView queryEndpoint={runtime.chartEndpoint} program={message.program} active={!busy && index === messages.length - 1} />)}</div>,
  }));
  const conversation = <AgentConversation key={`${graphId}:${conversationVersion}`} title={runtime.label}
    welcomeTitle={graphId === "talib_agent" ? "어떤 분석부터 해볼까요?" : jsonMode ? `${selected?.name ?? graphId} 테스트` : "무엇을 도와드릴까요?"}
    description={unifiedMode ? (selected ?? graphOption(unifiedChatGraphId)).description : graphId === "sec_modeling_agent" ? "수집된 공시의 모델링 상태와 결과를 조회하고 근거를 검색합니다. 실행은 요청한 범위에서만 진행합니다." : graphId === "talib_agent" ? "237개 TA-Lib 함수를 8개 주제로 탐색하세요. 질문을 선택하면 바로 분석을 시작합니다." : jsonMode ? "입력 스키마와 예시를 확인하고 JSON으로 그래프를 실행하세요." : `${selected?.name ?? graphId} 에이전트와 대화하세요.`}
    starters={jsonMode ? undefined : unifiedMode ? unifiedChatStarters : starterGroups.flatMap(group => group.starters)}
    externalHeader
    status={(error || discoveryNotice || runNotice || connecting || graphId === "technical_analysis_graph") ? <ChatNotice tone={error || discoveryNotice ? "error" : "status"}>{error ?? discoveryNotice ?? runNotice ?? (connecting ? "에이전트 연결 확인 중…" : selected?.description) ?? ""}{discoveryNotice && <Button variant="link" onClick={() => void reloadGraphs()}>목록 다시 불러오기</Button>}</ChatNotice> : undefined}
    composer={jsonMode ? <GraphTestInput key={graphId} description={selected?.description} schema={selected?.inputSchema} example={selected?.exampleInput} busy={busy} onRun={runGraph} onCancel={cancelRun} /> : undefined}
    nativeMessages={jsonMode ? undefined : nativeProjection.messages} executingToolCallIds={jsonMode ? undefined : nativeProjection.executingToolCallIds}
    busy={busy} messages={conversationMessages} onSend={sendMessage} onCancel={cancelRun} onReset={resetThread} />;
  const navigation = {
    history, historyLoading, historyError, busy, activeThreadId: threadId,
    onRefresh: refreshHistory, onNewChat: resetThread, onOpenThread: openThread, jsonMode,
  };
  return <ChatLayout title={runtime.label} navigation={navigation} headerActions={
    !fixedGraphId && <GraphSelector showGraphIds={runtime.id === "development"} graphs={graphs} value={graphId} onChange={selectGraph} disabled={busy} />
  }>{conversation}</ChatLayout>;
}
