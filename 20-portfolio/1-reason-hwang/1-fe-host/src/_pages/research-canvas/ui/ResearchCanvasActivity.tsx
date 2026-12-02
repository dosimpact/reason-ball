import { Brain, ChevronRight, ListTodo, Wrench } from "lucide-react";
import { useId, useState } from "react";
import { ConversationText } from "@/shared/ui/agent-conversation";
import type { CanvasActivity } from "../model/run-activity";

export function ResearchCanvasActivity({ activities, initialStatus, latest = activities.at(-1) }: {
  activities: CanvasActivity[];
  initialStatus?: string;
  latest?: CanvasActivity;
}) {
  const id = useId();
  const running = initialStatus !== undefined;
  const [expanded, setExpanded] = useState<boolean>();
  const open = expanded ?? running;
  const label = running && !open ? collapsedLabel(latest, running) : "실행 활동";
  const labelClass = `openui-behind-the-scenes__toggle-label${running ? " openui-behind-the-scenes__toggle-label--shimmer" : ""}`;
  const todos = activities.findLast(item => item.type === "todos")?.todos ?? [];
  const steps = activities.filter(item => item.type !== "todos");
  const completed = todos.filter(todo => todo.status === "completed").length;
  if (!activities.length) return <p role="status" className="research-canvas-activity">
    <span className={labelClass}>{initialStatus}</span>
  </p>;

  return <div className="research-canvas-activity">
    <div className="research-canvas-activity-header">
      <button type="button" className="research-canvas-activity-toggle" aria-expanded={open} aria-controls={id}
        onClick={() => setExpanded(!open)}>
        <ChevronRight className="research-canvas-activity-chevron" size={14} aria-hidden="true" />
        {running && !open && latest?.type === "tool" && <Wrench size={14} aria-hidden="true" />}
        <span className={labelClass}>{label}</span>
      </button>
      <span role={running ? "status" : undefined} className="research-canvas-activity-progress">
        {todos.length > 0 && <>
          <ListTodo size={14} aria-hidden="true" />
          {`할 일 ${completed}/${todos.length} 완료`}
        </>}
      </span>
    </div>
    <div id={id} hidden={!open}>
      {todos.length > 0 && <ul className="research-canvas-activity-items" aria-label="할 일 목록">
        {todos.map((todo, index) => <li className="research-canvas-activity-item" key={`${index}-${todo.content}`}>
          <ListTodo size={14} aria-hidden="true" />
          <span>
            {todo.content} <span className="research-canvas-activity-item-status" data-status={todo.status}>
              {todoStatusLabels[todo.status]}
            </span>
          </span>
        </li>)}
      </ul>}
      {steps.length > 0 && <ol className="research-canvas-activity-items" aria-label="실행 단계">
        {steps.map((item, index) => {
          if (item.type === "status") return <li key={`status-${index}`}>{item.message}</li>;
          if (item.type === "reasoning_summary") return <li className="research-canvas-activity-item" key={`reasoning-summary-${item.id}`}>
            <Brain size={14} aria-hidden="true" />
            <details className="research-canvas-reasoning-summary">
              <summary>추론 요약</summary>
              <ConversationText text={item.summary} />
            </details>
          </li>;
          return <li className="research-canvas-activity-item" key={`tool-${item.id}`}>
            <Wrench size={14} aria-hidden="true" />
            <span>
              {item.name} <span className="research-canvas-activity-item-status" data-status={item.status}>
                {toolStatus(item.status, running)}
              </span>
            </span>
          </li>;
        })}
      </ol>}
    </div>
  </div>;
}

const todoStatusLabels = { pending: "대기 중", in_progress: "진행 중", completed: "완료" } as const;

function collapsedLabel(latest: CanvasActivity | undefined, running: boolean) {
  if (latest?.type === "status") return latest.message;
  if (latest?.type === "tool") return `${latest.name} · ${toolStatus(latest.status, running)}`;
  return "실행 활동";
}

function toolStatus(status: Extract<CanvasActivity, { type: "tool" }>["status"], running: boolean) {
  if (status === "success") return "완료";
  if (status === "error") return "실패";
  return running ? "실행 중" : "완료 확인 안 됨";
}
