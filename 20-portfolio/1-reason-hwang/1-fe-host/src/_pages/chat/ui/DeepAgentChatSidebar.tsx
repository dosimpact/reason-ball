"use client";

import { History, MessageSquarePlus, PanelLeftClose, PanelLeftOpen, RefreshCw, X } from "lucide-react";
import { useId, useState } from "react";
import { Button } from "@/shared/ui/button";
import { Sheet, SheetClose, SheetContent, SheetTitle, SheetTrigger } from "@/shared/ui/sheet";
import type { ChatHistoryItem } from "../api/chatHistoryApi";

export type DeepAgentChatNavigation = {
  history: ChatHistoryItem[];
  historyLoading: boolean;
  historyError: string | null;
  busy: boolean;
  activeThreadId: string | null;
  onRefresh: () => Promise<void>;
  onNewChat: () => void;
  onOpenThread: (threadId: string) => Promise<void>;
};

const historyDate = new Intl.DateTimeFormat("ko-KR", { dateStyle: "medium", timeStyle: "short" });

function NewChatButton({ busy, onNewChat, collapsed = false }: Pick<DeepAgentChatNavigation, "busy" | "onNewChat"> & {
  collapsed?: boolean;
}) {
  return <Button
    type="button"
    size={collapsed ? "icon" : "default"}
    variant="outline"
    className="deep-agent-chat__new-chat"
    disabled={busy}
    onClick={onNewChat}
    aria-label={collapsed ? "새 대화" : undefined}
    title={collapsed ? "새 대화" : undefined}
  >
    <MessageSquarePlus aria-hidden="true" />
    {!collapsed && "새 대화"}
  </Button>;
}

function HistoryList({ history, historyLoading, historyError, busy, activeThreadId, onRefresh, onOpenThread }: DeepAgentChatNavigation) {
  return <div className="deep-agent-chat__history" aria-busy={historyLoading}>
    <div className="deep-agent-chat__history-heading">
      <span>대화 기록</span>
      <Button
        type="button"
        size="icon-sm"
        variant="ghost"
        disabled={busy || historyLoading}
        onClick={() => void onRefresh()}
        aria-label="새로고침"
        title="새로고침"
      >
        <RefreshCw aria-hidden="true" />
      </Button>
    </div>
    {historyLoading && !history.length && <p role="status">대화 기록을 불러오는 중…</p>}
    {historyError && <p role="alert">{historyError}</p>}
    {!historyLoading && !historyError && !history.length && <p>저장된 대화가 없습니다.</p>}
    <ul className="deep-agent-chat__history-list" aria-label="저장된 대화">
      {history.map(item => {
        const timestamp = Date.parse(item.updatedAt);
        return <li key={item.threadId}>
          <button
            type="button"
            className="deep-agent-chat__history-item"
            disabled={busy || historyLoading}
            aria-current={activeThreadId === item.threadId ? "true" : undefined}
            onClick={() => void onOpenThread(item.threadId)}
          >
            <span className="deep-agent-chat__history-title" title={item.title}>{item.title}</span>
            <span className="deep-agent-chat__history-meta">
              {Number.isFinite(timestamp) && <time dateTime={item.updatedAt}>{historyDate.format(timestamp)}</time>}
              {item.status === "busy" && <span>실행 중</span>}
            </span>
          </button>
        </li>;
      })}
    </ul>
  </div>;
}

export function DeepAgentChatSidebar(props: DeepAgentChatNavigation) {
  const [expanded, setExpanded] = useState(true);
  const historyId = useId();
  const toggleLabel = expanded ? "대화 기록 접기" : "대화 기록 펼치기";
  return <nav
    aria-label="대화 탐색"
    data-expanded={expanded}
    className="deep-agent-chat__sidebar"
  >
    <div className="deep-agent-chat__sidebar-actions">
      <NewChatButton busy={props.busy} onNewChat={props.onNewChat} collapsed={!expanded} />
      <Button
        type="button"
        size="icon"
        variant="ghost"
        aria-controls={historyId}
        aria-expanded={expanded}
        aria-label={toggleLabel}
        title={toggleLabel}
        onClick={() => setExpanded(value => !value)}
      >
        {expanded ? <PanelLeftClose aria-hidden="true" /> : <PanelLeftOpen aria-hidden="true" />}
      </Button>
    </div>
    <div className="deep-agent-chat__history-panel" id={historyId} hidden={!expanded}>
      {expanded && <HistoryList {...props} />}
    </div>
  </nav>;
}

export function DeepAgentChatMobileHistory(props: DeepAgentChatNavigation) {
  const [open, setOpen] = useState(false);
  return <Sheet open={open} onOpenChange={nextOpen => {
    setOpen(nextOpen);
    if (nextOpen) void props.onRefresh();
  }}>
    <SheetTrigger
      render={<Button type="button" size="icon" variant="ghost" className="deep-agent-chat__mobile-history" />}
      aria-label="대화 기록 열기"
      title="대화 기록 열기"
    >
      <History aria-hidden="true" />
    </SheetTrigger>
    <SheetContent side="left" showCloseButton={false} className="deep-agent-chat__history-sheet">
      <SheetTitle className="sr-only">대화 기록</SheetTitle>
      <nav aria-label="대화 탐색" className="deep-agent-chat__sidebar-actions">
        <NewChatButton busy={props.busy} onNewChat={() => { props.onNewChat(); setOpen(false); }} />
        <SheetClose
          render={<Button type="button" size="icon" variant="ghost" />}
          aria-label="대화 기록 닫기"
        >
          <X aria-hidden="true" />
        </SheetClose>
      </nav>
      <HistoryList {...props} onOpenThread={async id => { setOpen(false); await props.onOpenThread(id); }} />
    </SheetContent>
  </Sheet>;
}
