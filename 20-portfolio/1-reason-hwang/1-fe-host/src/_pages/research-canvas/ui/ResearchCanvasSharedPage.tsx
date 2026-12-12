"use client";

import { useEffect, useState } from "react";
import { Printer } from "lucide-react";

import { Button } from "@/shared/ui/button";

import { CanvasRequestError, getSharedDashboard, type SharedDashboard } from "../api/research-canvas";
import { ResearchCanvasGrid } from "./ResearchCanvasGrid";
import "./research-canvas.css";

type DashboardView =
  | { status: "loading" }
  | { status: "missing" }
  | { status: "failed" }
  | { status: "ready"; dashboard: SharedDashboard };

export function ResearchCanvasSharedPage({ shareId }: { shareId: string }) {
  const [view, setView] = useState<DashboardView>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    void getSharedDashboard(shareId, controller.signal).then(dashboard => {
      if (!controller.signal.aborted) setView({ status: "ready", dashboard });
    }).catch(error => {
      if (controller.signal.aborted) return;
      setView({ status: error instanceof CanvasRequestError && error.status === 404 ? "missing" : "failed" });
    });
    return () => controller.abort();
  }, [shareId, attempt]);

  return <main className="research-canvas-shell">
    <div className="research-canvas-workspace research-canvas-shared">
      {view.status === "ready" ? <>
        <header className="research-canvas-document-header">
          <div className="research-canvas-document-identity">
            <h1>{view.dashboard.title}</h1>
            <p className="research-canvas-shared-details">
              {[view.dashboard.topic, `저장 버전 ${view.dashboard.revision}`, "읽기 전용"].filter(Boolean).join(" · ")}
            </p>
          </div>
          <div className="research-canvas-document-controls">
            <Button variant="outline" onClick={() => window.print()}><Printer aria-hidden="true" /> 인쇄</Button>
          </div>
        </header>
        <ResearchCanvasGrid snapshot={view.dashboard.snapshot} mode="shared" />
      </> : <section className="research-canvas-shared-status">
        <h1>공유 대시보드</h1>
        {view.status === "loading" && <p role="status">대시보드를 불러오는 중…</p>}
        {view.status === "missing" && <p role="alert">이 공유 링크를 열 수 없습니다.</p>}
        {view.status === "failed" && <>
          <p role="alert">대시보드를 불러오지 못했습니다.</p>
          <Button variant="outline" onClick={() => {
            setView({ status: "loading" });
            setAttempt(current => current + 1);
          }}>다시 시도</Button>
        </>}
      </section>}
    </div>
  </main>;
}
