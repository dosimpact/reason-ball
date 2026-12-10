"use client";

import { useEffect, useState } from "react";
import { graphOption } from "../api/chatGraphApi";
import { InlineAnalysis } from "./InlineAnalysis";
import { PinnedCanvas } from "./canvas/PinnedCanvas";
import { CanvasSplitter } from "./canvas/CanvasSplitter";
import "./canvas/canvas.css";
import { GraphTestResult } from "./GraphTestResult";
import { GraphTestInput } from "./GraphTestInput";
import { SidebarTrigger } from "@/shared/ui/sidebar";
import { Button } from "@/shared/ui/button";
import { ChatHistory } from "./ChatHistory";
import { DeepAgentChatMobileHistory, DeepAgentChatSidebar } from "./DeepAgentChatSidebar";
import { unifiedChatStarters } from "./DeepAgentStarters";
import "./deep-agent-chat.css";
import "./deep-agent-chat-polish.css";
import { canvasAnalysisStarterGroups, inlineAnalysisStarterGroups } from "../model/technicalAnalysisStarters";
import { generalStarterGroups, secModelingStarterGroups, secResearchStarterGroups } from "../model/chatStarters";
import { talibStarterGroups } from "../model/talibStarters";
import { projectNativeToolMessages } from "../model/nativeToolMessages";
import { GraphSelector } from "./GraphSelector";
import { AgentConversation, ChatNotice, ConversationText } from "@/shared/ui/agent-conversation";
import { OutputView } from "@/shared/ui/intelligent-ui";
import { supportsChatCanvas, unifiedChatGraphId } from "../model/chatGraphs";
import { unifiedChatStarterGroups } from "../model/unifiedChatStarters";
import { useChat } from "../model/context/useChat";
import { pinItem, restorePinnedItems, serializePinnedItems, storageKey, type CanvasItemSelection, type PinnedCanvasItem } from "../model/pinnedCanvas";

export function ChatPage({ deepAgentLayout = false }: { deepAgentLayout?: boolean }) {
  const { fixedGraphId, runtime, runNotice, error, messages, resetThread, cancelRun, sendMessage, status, graphId, graphs, selectGraph, history, historyLoading, historyError, refreshHistory, openThread, threadId, conversationVersion, runGraph, graphResult, graphDiscoveryLoading, graphDiscoveryError, reloadGraphs } = useChat();
  const taMode = supportsChatCanvas(graphId);
  const unifiedMode = graphId === unifiedChatGraphId;
  const [pinned, setPinned] = useState<{ threadId: string | null; items: PinnedCanvasItem[] }>({ threadId: null, items: [] });
  const [canvasCollapsed, setCanvasCollapsed] = useState(false);
  const pinnedItems = pinned.threadId === threadId ? pinned.items : [];
  useEffect(() => {
    if (!threadId || !taMode) return;
    let items: PinnedCanvasItem[] = [];
    try { items = restorePinnedItems(window.localStorage.getItem(storageKey(runtime.id, threadId))); } catch { /* Browser storage may be disabled. */ }
    setPinned({ threadId, items });
  }, [threadId, taMode, runtime.id]);
  useEffect(() => {
    if (!threadId || pinned.threadId !== threadId || !taMode) return;
    try { window.localStorage.setItem(storageKey(runtime.id, threadId), serializePinnedItems(pinned.items)); } catch { /* Canvas remains usable when browser storage is full or disabled. */ }
  }, [threadId, pinned, taMode, runtime.id]);
  const changePinned = (update: (items: PinnedCanvasItem[]) => PinnedCanvasItem[]) => setPinned(previous => {
    const items = update(previous.threadId === threadId ? previous.items : []);
    return previous.threadId === threadId && items === previous.items ? previous : { threadId, items };
  });
  const addPinned = (selection: CanvasItemSelection, messageId: string, reportId?: string) => {
    if (!threadId) return;
    setPinned(previous => ({ threadId, items: pinItem(previous.threadId === threadId ? previous.items : [], selection, messageId, reportId) }));
    setCanvasCollapsed(false);
  };
  const canvasVisible = taMode && pinnedItems.length > 0 && !canvasCollapsed;
  const connecting = Boolean(fixedGraphId && graphDiscoveryLoading);
  const busy = connecting || status === "streaming" || status === "creating_thread" || status === "loading_history";
  const selected = graphs.find(graph => graph.id === graphId);
  const jsonMode = selected?.mode === "json";
  const discoveryNotice = graphDiscoveryError ?? selected?.schemaError;
  const starterGroups = unifiedMode ? unifiedChatStarterGroups
    : graphId === "talib_agent" ? talibStarterGroups
    : graphId === "technical_analysis_agent" ? inlineAnalysisStarterGroups
    : taMode ? canvasAnalysisStarterGroups
    : graphId === "sec_modeling_agent" ? secModelingStarterGroups
    : graphId === "sec_deep_agent" ? secResearchStarterGroups
    : generalStarterGroups;
  const nativeProjection = projectNativeToolMessages(messages);
  const conversationMessages = jsonMode ? graphResult === undefined ? [] : [{ id: "graph-test-result", role: "assistant" as const, content: "실행 결과", view: <GraphTestResult result={graphResult} /> }] : messages.map((message, index) => ({
    id: message.id, role: message.role === "user" ? "user" as const : "assistant" as const,
    content: message.content,
    view: <div>{message.content && <ConversationText text={message.content} />}{message.program && (graphId === "technical_analysis_agent" ? <InlineAnalysis program={message.program} active={!busy && index === messages.length - 1} /> : <OutputView queryEndpoint={runtime.chartEndpoint} program={message.program} canvasItems={message.canvasItems} active={!busy && index === messages.length - 1} onCanvasAdd={taMode ? selection => addPinned(selection, message.id, message.presentationId) : undefined} />)}</div>,
  }));
  const conversation = <AgentConversation key={`${graphId}:${conversationVersion}`} title={runtime.label} resetLabel={jsonMode ? "새 실행" : "새 대화"}
    welcomeTitle={graphId === "talib_agent" ? "어떤 분석부터 해볼까요?" : jsonMode ? `${selected?.name ?? graphId} 테스트` : "무엇을 도와드릴까요?"}
    description={unifiedMode ? (selected ?? graphOption(unifiedChatGraphId)).description : graphId === "sec_modeling_agent" ? "수집된 공시의 모델링 상태와 결과를 조회하고 근거를 검색합니다. 실행은 요청한 범위에서만 진행합니다." : graphId === "talib_agent" ? "237개 TA-Lib 함수를 8개 주제로 탐색하세요. 질문을 선택하면 바로 분석을 시작합니다." : jsonMode ? "입력 스키마와 예시를 확인하고 JSON으로 그래프를 실행하세요." : `${selected?.name ?? graphId} 에이전트와 대화하세요.`}
    starters={deepAgentLayout && !jsonMode ? unifiedChatStarters : undefined}
    starterGroups={jsonMode || deepAgentLayout ? undefined : starterGroups}
    externalHeader={deepAgentLayout}
    headerLeading={<SidebarTrigger className="md:hidden" aria-label="메뉴 열기" />}
    headerControls={deepAgentLayout ? undefined : <div className="agent-conversation__header-controls">
      {!fixedGraphId && <GraphSelector showGraphIds={runtime.id === "development"} graphs={graphs} value={graphId} onChange={selectGraph} disabled={busy} />}
      {taMode && pinnedItems.length > 0 && canvasCollapsed && <Button size="sm" variant="outline" onClick={() => setCanvasCollapsed(false)}>Canvas ({pinnedItems.length})</Button>}
      {<ChatHistory label={jsonMode ? "실행 기록" : "대화 기록"} items={history} loading={historyLoading} error={historyError} disabled={busy} selectedId={threadId} onRefresh={refreshHistory} onSelect={openThread} />}
    </div>}
    status={(error || discoveryNotice || runNotice || connecting || graphId === "technical_analysis_graph") ? <ChatNotice tone={error || discoveryNotice ? "error" : "status"}>{error ?? discoveryNotice ?? runNotice ?? (connecting ? "에이전트 연결 확인 중…" : selected?.description) ?? ""}{discoveryNotice && <Button variant="link" onClick={() => void reloadGraphs()}>목록 다시 불러오기</Button>}</ChatNotice> : undefined}
    composer={jsonMode ? <GraphTestInput key={graphId} description={selected?.description} schema={selected?.inputSchema} example={selected?.exampleInput} busy={busy} onRun={runGraph} onCancel={cancelRun} /> : undefined}
    nativeMessages={jsonMode ? undefined : nativeProjection.messages} executingToolCallIds={jsonMode ? undefined : nativeProjection.executingToolCallIds}
    busy={busy} messages={conversationMessages} onSend={sendMessage} onCancel={cancelRun} onReset={resetThread} />;
  const workspace = taMode
    ? <div className={`ta-canvas-workspace${canvasVisible ? " ta-canvas-open" : ""}`}><div className="ta-canvas-chat">{conversation}</div>{canvasVisible && <><CanvasSplitter /><PinnedCanvas items={pinnedItems} queryEndpoint={runtime.chartEndpoint} busy={busy} onChange={changePinned} onClose={() => setCanvasCollapsed(true)} onAsk={(question, context) => void sendMessage(question, context)} /></>}</div>
    : conversation;
  if (!deepAgentLayout) return workspace;

  const navigation = {
    history, historyLoading, historyError, busy, activeThreadId: threadId,
    onRefresh: refreshHistory, onNewChat: resetThread, onOpenThread: openThread,
  };
  return <div className="deep-agent-chat">
    <DeepAgentChatSidebar {...navigation} />
    <div className="deep-agent-chat__main">
      <header className="deep-agent-chat__header">
        <SidebarTrigger className="deep-agent-chat__host-menu md:hidden" aria-label="메뉴 열기" />
        <DeepAgentChatMobileHistory {...navigation} />
        <h1>{runtime.label}</h1>
        {taMode && pinnedItems.length > 0 && canvasCollapsed && <Button size="sm" variant="outline" onClick={() => setCanvasCollapsed(false)}>Canvas ({pinnedItems.length})</Button>}
      </header>
      {workspace}
    </div>
  </div>;
}
