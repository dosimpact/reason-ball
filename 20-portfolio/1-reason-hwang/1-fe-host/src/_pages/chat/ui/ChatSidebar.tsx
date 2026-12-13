"use client";

import { History, MessageSquarePlus, PanelLeftClose, PanelLeftOpen, RefreshCw, X } from "lucide-react";
import { useId, useState } from "react";
import { Button } from "@/shared/ui/button";
import { Sheet, SheetClose, SheetContent, SheetTitle, SheetTrigger } from "@/shared/ui/sheet";
import type { ChatHistoryItem } from "../api/chatHistoryApi";

export type ChatNavigation = {
  history: ChatHistoryItem[];
  historyLoading: boolean;
  historyError: string | null;
  busy: boolean;
  activeThreadId: string | null;
  onRefresh: () => Promise<void>;
  onNewChat: () => void;
  jsonMode?: boolean;
  onOpenThread: (threadId: string) => Promise<void>;
};

const historyDate = new Intl.DateTimeFormat("ko-KR", { dateStyle: "medium", timeStyle: "short" });

function NewChatButton({ busy, onNewChat, jsonMode, collapsed = false }: Pick<ChatNavigation, "busy" | "onNewChat" | "jsonMode"> & {
  collapsed?: boolean;
}) {
  const label = jsonMode ? "새 실행" : "새 대화";
  return <Button
    type="button"
    size={collapsed ? "icon" : "default"}
    variant="outline"
    className="chat-workspace__new-chat"
    disabled={busy}
    onClick={onNewChat}
    aria-label={collapsed ? label : undefined}
    title={collapsed ? label : undefined}
  >
    <MessageSquarePlus aria-hidden="true" />
    {!collapsed && label}
  </Button>;
}

function HistoryList({ history, historyLoading, historyError, busy, activeThreadId, onRefresh, onOpenThread, jsonMode }: ChatNavigation) {
  const record = jsonMode ? "실행" : "대화";
  return <div className="chat-workspace__history" aria-busy={historyLoading}>
    <div className="chat-workspace__history-heading">
      <span>{record} 기록</span>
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
    {historyLoading && !history.length && <p role="status">{record} 기록을 불러오는 중…</p>}
    {historyError && <p role="alert">{historyError}</p>}
    {!historyLoading && !historyError && !history.length && <p>{jsonMode ? "저장된 실행이 없습니다." : "저장된 대화가 없습니다."}</p>}
    <ul className="chat-workspace__history-list" aria-label={`저장된 ${record}`}>
      {history.map(item => {
        const timestamp = Date.parse(item.updatedAt);
        return <li key={item.threadId}>
          <button
            type="button"
            className="chat-workspace__history-item"
            disabled={busy || historyLoading}
            aria-current={activeThreadId === item.threadId ? "true" : undefined}
            onClick={() => void onOpenThread(item.threadId)}
          >
            <span className="chat-workspace__history-title" title={item.title}>{item.title}</span>
            <span className="chat-workspace__history-meta">
              {Number.isFinite(timestamp) && <time dateTime={item.updatedAt}>{historyDate.format(timestamp)}</time>}
              {item.status === "busy" && <span>실행 중</span>}
            </span>
          </button>
        </li>;
      })}
    </ul>
  </div>;
}

export function ChatSidebar(props: ChatNavigation) {
  const [expanded, setExpanded] = useState(true);
  const historyId = useId();
  const label = props.jsonMode ? "실행 기록" : "대화 기록";
  const toggleLabel = `${label} ${expanded ? "접기" : "펼치기"}`;
  return <nav
    aria-label="대화 탐색"
    data-expanded={expanded}
    className="chat-workspace__sidebar"
  >
    <div className="chat-workspace__sidebar-actions">
      <NewChatButton busy={props.busy} jsonMode={props.jsonMode} onNewChat={props.onNewChat} collapsed={!expanded} />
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
    <div className="chat-workspace__history-panel" id={historyId} hidden={!expanded}>
      {expanded && <HistoryList {...props} />}
    </div>
  </nav>;
}

export function ChatMobileHistory(props: ChatNavigation) {
  const [open, setOpen] = useState(false);
  const label = props.jsonMode ? "실행 기록" : "대화 기록";
  return <Sheet open={open} onOpenChange={nextOpen => {
    setOpen(nextOpen);
    if (nextOpen) void props.onRefresh();
  }}>
    <SheetTrigger
      render={<Button type="button" size="icon" variant="ghost" className="chat-workspace__mobile-history" />}
      aria-label={`${label} 열기`}
      title={`${label} 열기`}
    >
      <History aria-hidden="true" />
    </SheetTrigger>
    <SheetContent side="left" showCloseButton={false} className="chat-workspace__history-sheet">
      <SheetTitle className="sr-only">{label}</SheetTitle>
      <nav aria-label="대화 탐색" className="chat-workspace__sidebar-actions">
        <NewChatButton busy={props.busy} jsonMode={props.jsonMode} onNewChat={() => { props.onNewChat(); setOpen(false); }} />
        <SheetClose
          render={<Button type="button" size="icon" variant="ghost" />}
          aria-label={`${label} 닫기`}
        >
          <X aria-hidden="true" />
        </SheetClose>
      </nav>
      <HistoryList {...props} onOpenThread={async id => { setOpen(false); await props.onOpenThread(id); }} />
    </SheetContent>
  </Sheet>;
}
