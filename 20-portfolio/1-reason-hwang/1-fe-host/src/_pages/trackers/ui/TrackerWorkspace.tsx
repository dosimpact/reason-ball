"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { ThemeToggle } from "@/shared/ui/theme-toggle";
import { useTrackerProject, type TrackerBundleState } from "../model/use-tracker-project";
import { GenericDashboard } from "./GenericDashboard";
import { GoldDashboard } from "./GoldDashboard";
import { SeriesViewerModal } from "./TrackerCharts";
import { TrackerRunbook } from "./TrackerRunbook";
import { TrackerScenarios } from "./TrackerScenarios";
import { TrackerSources } from "./TrackerSources";
import styles from "./trackers.module.css";

type WorkspaceTab = "flow" | "daily" | "decision" | "sources" | "runbook";

const TABS: Array<{ id: WorkspaceTab; label: string }> = [
  { id: "flow", label: "Macro Flow" },
  { id: "daily", label: "지표 추이 및 분석" },
  { id: "decision", label: "투자 시나리오" },
  { id: "sources", label: "Data Sources" },
  { id: "runbook", label: "Guide & Runbook" },
];

export function TrackerWorkspaceView({
  projectId,
  isAuthenticated,
  state,
  initialTab = "flow",
}: {
  projectId: string;
  isAuthenticated: boolean;
  state: TrackerBundleState;
  initialTab?: WorkspaceTab;
}) {
  const router = useRouter();
  const [activeTab, setActiveTab] = useState<WorkspaceTab>(initialTab);
  const [selectedSeriesKey, setSelectedSeriesKey] = useState<string | null>(null);

  if (!isAuthenticated) {
    return (
      <div className={styles.scope}>
        <section className="rounded-lg border border-border bg-card p-6">
          <h1 className="text-xl font-semibold">Macro Trackers</h1>
          <p className="mt-2 text-sm text-muted-foreground">
            트래커 조회는 로그인된 세션(게스트 포함)에서만 가능합니다.
          </p>
          <Link
            href="/research-canvas"
            className="mt-4 inline-flex rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90"
          >
            리서치 캔버스에서 게스트로 시작하기
          </Link>
        </section>
      </div>
    );
  }

  const projects = state.registry?.projects ?? [];
  const activeSeriesItem = selectedSeriesKey ? state.series?.series?.[selectedSeriesKey] : null;
  const activeSeriesMeta = state.detail?.sources?.indicators?.find(i => i.key === selectedSeriesKey);
  const pageTitle =
    state.detail?.mode === "gold-legacy" && activeTab === "flow"
      ? "Gold Macro Flow"
      : `${state.detail?.meta.name ?? projectId} · ${TABS.find(t => t.id === activeTab)?.label ?? "Macro Flow"}`;

  return (
    <div className={styles.scope}>
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-4">
        <div className="flex min-w-0 flex-col gap-1">
          <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
            Macro Trackers {state.registry ? `· Snapshot ${state.registry.snapshotId}` : ""}
          </p>
          <h1 className="text-2xl font-bold tracking-tight">{pageTitle}</h1>
          <p className="max-w-3xl text-sm text-muted-foreground">
            {state.detail?.meta.summary ?? "승인·게시된 스냅샷 기반 매크로 리서치 트래커"}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-2">
            <label htmlFor="tracker-project-select" className="sr-only">
              프로젝트 선택
            </label>
            <select
              id="tracker-project-select"
              aria-label="프로젝트 선택"
              value={projectId}
              onChange={event => {
                const nextId = event.target.value;
                if (nextId && nextId !== projectId) router.push(`/trackers/${nextId}`);
              }}
              className="rounded-md border border-border bg-card px-3 py-1.5 text-xs font-medium text-foreground shadow-xs focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/25"
            >
              {(projects.length
                ? projects
                : [
                    { id: "gold", label: "Gold (금)", ticker: "IAU", mode: "gold-legacy" },
                    { id: "copper", label: "Copper (구리)", ticker: "CPER", mode: "generic" },
                    { id: "btc", label: "Bitcoin (비트코인)", ticker: "BTC/USD", mode: "generic" },
                  ]
              ).map(proj => (
                <option key={proj.id} value={proj.id}>
                  {proj.label} · {proj.ticker}
                </option>
              ))}
            </select>
          </div>
          <button
            type="button"
            onClick={state.refresh}
            className="inline-flex items-center gap-1.5 rounded-md border border-border bg-card px-3 py-1.5 text-xs font-medium hover:bg-muted"
          >
            <RefreshCw className={`size-3.5 ${state.loading ? "animate-spin" : ""}`} aria-hidden="true" />
            게시본 다시 읽기
          </button>
          <ThemeToggle />
        </div>
      </header>

      <nav
        aria-label="트래커 탭"
        className="flex gap-1 overflow-x-auto border-b border-border"
      >
        {TABS.map(tab => (
          <button
            key={tab.id}
            type="button"
            aria-current={activeTab === tab.id ? "page" : undefined}
            onClick={() => setActiveTab(tab.id)}
            className={`-mb-px shrink-0 border-b-2 px-3 py-2 text-sm font-medium ${
              activeTab === tab.id
                ? "border-primary text-foreground"
                : "border-transparent text-muted-foreground hover:text-foreground"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </nav>

      {state.loading && !state.detail && (
        <div className="rounded-lg border border-border bg-card p-6 text-sm text-muted-foreground">
          게시된 스냅샷을 불러오는 중…
        </div>
      )}

      {state.error && (
        <div
          role="alert"
          className="rounded-lg border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive"
        >
          <strong>조회 오류{state.errorStatus ? ` (HTTP ${state.errorStatus})` : ""}:</strong>{" "}
          {state.error}
        </div>
      )}

      {state.detail && !state.error && (
        <>
          {(activeTab === "flow" || activeTab === "daily") &&
            (state.detail.mode === "gold-legacy" ? (
              <GoldDashboard
                section={activeTab}
                detail={state.detail}
                series={state.series}
                scoreHistory={state.scoreHistory}
                correlations={state.correlations}
                goldRows={state.goldRows}
                onSelectSeries={setSelectedSeriesKey}
              />
            ) : (
              <GenericDashboard
                section={activeTab}
                detail={state.detail}
                series={state.series}
                scoreHistory={state.scoreHistory}
                correlations={state.correlations}
                modelComparison={state.modelComparison}
                onSelectSeries={setSelectedSeriesKey}
              />
            ))}
          {activeTab === "decision" && <TrackerScenarios decisions={state.detail.decisions} />}
          {activeTab === "sources" && (
            <TrackerSources
              detail={state.detail}
              series={state.series}
              onSelectSeries={setSelectedSeriesKey}
            />
          )}
          {activeTab === "runbook" && <TrackerRunbook detail={state.detail} />}
        </>
      )}

      {selectedSeriesKey && activeSeriesItem && (
        <SeriesViewerModal
          title={activeSeriesMeta?.name ?? selectedSeriesKey}
          item={activeSeriesItem}
          note={activeSeriesMeta?.note}
          onClose={() => setSelectedSeriesKey(null)}
        />
      )}
    </div>
  );
}

export function TrackerWorkspace({
  initialProjectId,
  isAuthenticated,
}: {
  initialProjectId: string;
  isAuthenticated: boolean;
}) {
  const state = useTrackerProject(initialProjectId, isAuthenticated);
  return (
    <TrackerWorkspaceView
      projectId={initialProjectId}
      isAuthenticated={isAuthenticated}
      state={state}
    />
  );
}
