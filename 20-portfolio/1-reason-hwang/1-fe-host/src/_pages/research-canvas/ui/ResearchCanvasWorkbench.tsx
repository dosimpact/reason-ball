"use client";

import { useSyncExternalStore, type ReactNode } from "react";
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/shared/ui/resizable";

const desktop = "(min-width: 1024px)";

function subscribe(listener: () => void) {
  const media = window.matchMedia(desktop);
  media.addEventListener("change", listener);
  return () => media.removeEventListener("change", listener);
}

export function ResearchCanvasWorkbench({ canvas, chat }: { canvas: ReactNode; chat: ReactNode }) {
  const canResize = useSyncExternalStore(subscribe, () => window.matchMedia(desktop).matches, () => false);
  return (
    <ResizablePanelGroup className="research-canvas-workbench" orientation="horizontal" disabled={!canResize}>
      <ResizablePanel id="research-canvas-workbench-canvas" className="research-canvas-workbench-panel" defaultSize="70%" minSize="40%">
        {canvas}
      </ResizablePanel>
      <ResizableHandle
        aria-label="캔버스와 분석 대화 너비 조절"
        title="드래그 또는 방향키로 너비 조절 · 두 번 클릭하여 초기화"
        className="research-canvas-workbench-divider"
        withHandle
      />
      <ResizablePanel id="research-canvas-workbench-chat" className="research-canvas-workbench-panel" defaultSize="30%" minSize="30%">
        {chat}
      </ResizablePanel>
    </ResizablePanelGroup>
  );
}
