import { ChevronRight } from "lucide-react";
import { useId, useState } from "react";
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
  const label = running && !open && latest
    ? latest.type === "status" ? latest.message : `${latest.name} · ${toolStatus(latest.status, running)}`
    : "실행 활동";
  const labelClass = `openui-behind-the-scenes__toggle-label${running ? " openui-behind-the-scenes__toggle-label--shimmer" : ""}`;
  if (!activities.length) return <p role="status" className="research-canvas-activity">
    <span className={labelClass}>{initialStatus}</span>
  </p>;

  return <div className="research-canvas-activity">
    <button type="button" className="research-canvas-activity-toggle" aria-expanded={open} aria-controls={id}
      onClick={() => setExpanded(!open)}>
      <ChevronRight size={14} aria-hidden="true" />
      <span className={labelClass}>
        {label}
      </span>
    </button>
    <div id={id} hidden={!open}>
      <ol className="research-canvas-activity-items" aria-label="실행 단계">
        {activities.map((item, index) => item.type === "status"
          ? <li key={`status-${index}`}>{item.message}</li>
          : <li key={`tool-${item.id}`}>
            {item.name} <span className="research-canvas-activity-tool-status" data-status={item.status}>
              {toolStatus(item.status, running)}
            </span>
          </li>)}
      </ol>
    </div>
  </div>;
}

function toolStatus(status: Extract<CanvasActivity, { type: "tool" }>["status"], running: boolean) {
  if (status === "success") return "완료";
  if (status === "error") return "실패";
  return running ? "실행 중" : "완료 확인 안 됨";
}
