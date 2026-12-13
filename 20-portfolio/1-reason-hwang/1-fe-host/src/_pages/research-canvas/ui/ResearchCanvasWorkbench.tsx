"use client";

import { useSyncExternalStore, type ReactNode } from "react";
import { Button } from "@/shared/ui/button";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/shared/ui/resizable";

export type WorkbenchPane = "canvas" | "chat";

export const workbenchDesktop = "(min-width: 1024px)";
const canvasPanel = "research-canvas-workbench-canvas";
const chatPanel = "research-canvas-workbench-chat";

function subscribe(listener: () => void) {
  const media = window.matchMedia(workbenchDesktop);
  media.addEventListener("change", listener);
  return () => media.removeEventListener("change", listener);
}

export function ResearchCanvasWorkbench({
  canvas, chat, activePane, onPaneChange, selectionActions,
}: {
  canvas: ReactNode;
  chat: ReactNode;
  activePane: WorkbenchPane;
  onPaneChange: (pane: WorkbenchPane) => void;
  selectionActions?: ReactNode;
}) {
  const canResize = useSyncExternalStore(subscribe, () => window.matchMedia(workbenchDesktop).matches, () => true);
  return <>
    <ResizablePanelGroup className="research-canvas-workbench" orientation="horizontal" disabled={!canResize} data-active-pane={activePane}>
      <ResizablePanel id={canvasPanel} className="research-canvas-workbench-panel" defaultSize="70%" minSize="40%"
        inert={!canResize && activePane !== "canvas"}>
        {canvas}
        {selectionActions}
      </ResizablePanel>
      <ResizableHandle
        aria-label="캔버스와 분석 대화 너비 조절"
        title="드래그 또는 방향키로 너비 조절 · 두 번 클릭하여 초기화"
        className="research-canvas-workbench-divider"
        withHandle
      />
      <ResizablePanel id={chatPanel} className="research-canvas-workbench-panel" defaultSize="30%" minSize="224px"
        inert={!canResize && activePane !== "chat"}>
        {chat}
      </ResizablePanel>
    </ResizablePanelGroup>
    <div className="research-canvas-mobile-footer">
      <nav className="research-canvas-mobile-nav" aria-label="작업 영역 전환">
        <Button type="button" variant={activePane === "canvas" ? "secondary" : "ghost"}
          aria-pressed={activePane === "canvas"} aria-controls={canvasPanel} onClick={() => onPaneChange("canvas")}>캔버스</Button>
        <Button type="button" variant={activePane === "chat" ? "secondary" : "ghost"}
          aria-pressed={activePane === "chat"} aria-controls={chatPanel} onClick={() => onPaneChange("chat")}>대화</Button>
      </nav>
    </div>
  </>;
}
