import { canvasRunEvents } from "./canvas-run-stream";
import { Client } from "@langchain/langgraph-sdk";
import { z } from "zod/v4";
import { OpenuiSystemPromptSpec } from "@/shared/config";
import { withBase, fetchTechnicalAnalysisChart, withQueryDeadline } from "@/shared/ui/intelligent-ui";
import { researchCanvasDocument, researchCanvasSnapshot, type Draft, type Query, type ResearchCanvas, type Snapshot } from "../model/research-canvas";
import { canvasSummary } from "../model/storage";
import { canonicalCanvasSnapshot } from "../model/canvas-program";
import type { CanvasQueryEvidence } from "../model/canvas-evidence";
import { researchCanvasPatchEvent, researchCanvasProgram } from "@/shared/lib/research-canvas-snapshot";

import { canvasReasoningSummaryEvent, canvasStatusEvent, canvasTodosEvent, canvasToolEvent, type CanvasActivity } from "../model/run-activity";

const runtime = "/api/fastapi-langgraph";
const graphId = "research_canvas_agent";
const supportsExtendedCharts = ["lineSeries", "focusAxis"].every(key =>
  Object.hasOwn(OpenuiSystemPromptSpec.schema.$defs.Chart.properties, key)
);
const shares = "/api/research-canvas/shares";
export const researchCanvasChartEndpoint = `${runtime}/technical-analysis/chart`;
export const researchCanvasCatalogEndpoint = `${runtime}/technical-analysis/catalog`;
const researchCanvasSkill = z.object({ id: z.string(), label: z.string(), description: z.string() });
export type ResearchCanvasSkill = z.infer<typeof researchCanvasSkill>;

export async function readResearchCanvasSkills(signal: AbortSignal): Promise<ResearchCanvasSkill[]> {
  const response = await fetch(withBase(`${runtime}/research-canvas/data/skills`), { signal });
  if (!response.ok) throw new Error("리서치 스킬 목록을 불러오지 못했습니다.");
  return z.array(researchCanvasSkill).parse(await response.json());
}

export async function readSecPilotAvailability(signal: AbortSignal) {
  const response = await fetch(withBase(`${runtime}/research-canvas/data/sec-pilot-availability`), { signal });
  if (!response.ok) return false;
  const result = z.object({ available: z.boolean() }).safeParse(await response.json());
  return result.success && result.data.available;
}
async function fetchCanvas(input: RequestInfo | URL, init?: RequestInit) {
  const response = await fetch(input, init);
  if (response.status === 401) window.location.replace(withBase("/research-canvas"));
  return response;
}

export function researchCanvasClient() {
  return new Client({ callerOptions: { fetch: fetchCanvas, maxRetries: 0 }, apiUrl: new URL(withBase(runtime), window.location.origin).href });
}
export async function createThread(client: Client, signal?: AbortSignal) {
  const thread = await client.threads.create({ graphId, metadata: { graph_id: graphId }, signal });
  return thread.thread_id;
}

export type CanvasPatch = z.infer<typeof researchCanvasPatchEvent>;
const researchCanvasEvent = z.discriminatedUnion("type", [
  canvasStatusEvent.extend({ activity: canvasToolEvent.omit({ type: true }).optional() }),
  canvasTodosEvent,
  canvasReasoningSummaryEvent,
  researchCanvasPatchEvent,
  z.object({ type: z.literal("error"), message: z.string() }),
  z.object({ type: z.literal("answer"), message: z.string(), program: researchCanvasProgram.optional() }),
  z.object({ type: z.literal("done"), message: z.string().optional(), answer: z.string().optional() }),
]);

type CanvasContext = Omit<Draft, "program"> & { statement?: string; parentId?: string; queryIsCurrent?: boolean; evidence?: CanvasQueryEvidence[] };

const activeInput = z.object({
  turnId: z.string().min(1), question: z.string().min(1), expectedRevision: z.number().int().nonnegative(),
});
const activeRun = z.object({
  run_id: z.string().regex(/^[a-zA-Z0-9_-]+$/), status: z.enum(["pending", "running"]),
  kwargs: z.object({ input: activeInput }),
});
export type ActiveCanvasRun = z.infer<typeof activeInput> & { runId: string };

export async function getActiveCanvasRun(threadId: string, signal?: AbortSignal): Promise<ActiveCanvasRun | undefined> {
  const path = `${runtime}/threads/${encodeURIComponent(threadId)}/runs?limit=10&select=run_id&select=status&select=kwargs`;
  const rows = z.array(z.unknown()).parse(await request(path, { signal }, 4000));
  const active = rows.flatMap(row => {
    const result = activeRun.safeParse(row);
    return result.success ? [result.data] : [];
  });
  const run = active.find(item => item.status === "running") ?? active[0];
  return run && { runId: run.run_id, ...run.kwargs.input };
}

type CanvasObserver = {
  threadId: string; signal: AbortSignal;
  onActivity: (event: CanvasActivity) => void;
  onPatch: (patch: CanvasPatch) => void;
  onReplayStart?: () => void;
};

export async function runResearchCanvas(options: CanvasObserver & {
  client: Client; question: string; expectedRevision: number; turnId: string;
  canvas?: CanvasContext[]; selectedIds?: string[]; skillIds?: string[];
  quote?: { id: string; text: string }; onRun: (run: string) => void;
}) {
  const { client, threadId, signal, question, expectedRevision, turnId, quote, canvas, selectedIds, skillIds } = options;
  const initial = client.runs.stream(threadId, graphId, {
    input: {
      supportsExtendedCharts,
      question, expectedRevision, turnId, quote, canvas, selectedIds, skillIds, contextMode: "auto",
    },
    streamMode: ["custom"], signal, onDisconnect: "continue",
  });
  const lookup = async () => {
    const active = await getActiveCanvasRun(threadId, signal);
    return active?.turnId === turnId ? active.runId : undefined;
  };
  return observeCanvasRun(options, canvasRunEvents({ ...options, initial, lookup }));
}

export async function joinResearchCanvas(options: CanvasObserver & { client?: Client; runId: string }) {
  const client = options.client ?? researchCanvasClient();
  return observeCanvasRun(options, canvasRunEvents({ ...options, client }));
}

async function observeCanvasRun({ onActivity, onPatch }: CanvasObserver, events: AsyncIterable<unknown>) {
  let answer: string | undefined;
  let inlineChatProgram: string | undefined;
  let done: Extract<z.infer<typeof researchCanvasEvent>, { type: "done" }> | undefined;
  for await (const event of events) {
    const message = researchCanvasEvent.parse(event);
    if (message.type === "status") {
      onActivity(message.activity ? { type: "tool", ...message.activity } : { type: "status", message: message.message });
    }
    if (message.type === "todos" || message.type === "reasoning_summary") onActivity(message);
    if (message.type === "patch") onPatch(message);
    if (message.type === "answer") {
      answer = message.message;
      inlineChatProgram = message.program;
    }
    if (message.type === "done") done = message;
    if (message.type === "error") throw new Error(message.message);
  }
  if (!done) throw new Error("리서치 캔버스 실행이 완료되기 전에 연결이 종료되었습니다.");
  return { answer: done.answer ?? answer ?? done.message, inlineChatProgram };
}

export class CanvasRequestError extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}

const serverDraft = z.object({ document: researchCanvasDocument.transform(canonicalCanvasSnapshot), revision: z.number().int().positive() });
export type ServerDraft = z.infer<typeof serverDraft>;
type DraftChanges = Partial<Omit<ResearchCanvas, "ticker" | "program" | "state" | "queryData">> & { program?: string | null; state?: Snapshot["state"] | null; queryData?: Snapshot["queryData"] | null };

function draftPath(threadId: string) {
  return `${runtime}/research-canvas/drafts/${encodeURIComponent(threadId)}`;
}

export async function getDraft(threadId: string, signal?: AbortSignal) {
  try { return serverDraft.parse(await request(draftPath(threadId), { signal })); }
  catch (error) {
    if (error instanceof CanvasRequestError && error.status === 404) return undefined;
    throw error;
  }
}

export async function isCanvasThreadRunning(threadId: string, signal: AbortSignal) {
  const { status } = z.object({ status: z.string() }).parse(await request(
    `${runtime}/threads/${encodeURIComponent(threadId)}`, { signal }, 4000,
  ));
  return status === "busy";
}

/** Wait for the submitted turn, including a brief lag between idle and draft visibility. */
export async function recoverCanvasRun(thread: string, turnId: string, signal: AbortSignal) {
  const unavailable = "서버에서 실행 결과를 확인할 수 없습니다. 캔버스를 다시 불러오세요.";
  try {
    return await withQueryDeadline(async bounded => {
      let unknownChecks = 0;
      let idleChecks = 0;
      for (;;) {
        bounded.throwIfAborted();
        const running = await isCanvasThreadRunning(thread, bounded).catch(() => undefined);
        bounded.throwIfAborted();
        const draft = await getDraft(thread, bounded).catch(() => undefined);
        bounded.throwIfAborted();
        const turn = draft?.document.conversation.find(item => item.id === turnId);
        if (draft && turn && turn.status !== "pending") return draft;
        idleChecks = running === false && draft && !turn ? idleChecks + 1 : 0;
        if (draft && idleChecks >= 3) return draft;
        unknownChecks = !draft || running === undefined || (running === false && turn?.status === "pending")
          ? unknownChecks + 1 : 0;
        if (unknownChecks >= 3) throw new Error(unavailable);
        await new Promise<void>(resolve => {
          const finish = () => {
            clearTimeout(timer);
            bounded.removeEventListener("abort", finish);
            resolve();
          };
          const timer = setTimeout(finish, 1000);
          bounded.addEventListener("abort", finish, { once: true });
        });
      }
    }, signal, 120_000);
  } catch {
    signal.throwIfAborted();
    throw new Error(unavailable);
  }
}

export async function saveDraft(threadId: string, expectedRevision: number, changes: DraftChanges, signal?: AbortSignal) {
  return serverDraft.parse(await request(draftPath(threadId), { ...json("PATCH", { expectedRevision, changes }), signal }));
}

async function request(path: string, init?: RequestInit, timeoutMs?: number): Promise<unknown> {
  return withQueryDeadline(async signal => {
    const response = await fetchCanvas(withBase(path), { cache: "no-store", ...init, signal });
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      throw new CanvasRequestError(typeof body?.detail === "string" ? body.detail : `요청에 실패했습니다 (${response.status}).`, response.status);
    }
    return response.status === 204 ? null : response.json();
  }, init?.signal ?? undefined, timeoutMs);
}
export async function fetchMetalPositions(metal: unknown) {
  const value = z.enum(["gold", "silver", "copper"]).parse(metal);
  return request(`${runtime}/research-canvas/data/positions?metal=${value}`);
}

const monthlyComparisonRequest = z.strictObject({
  series_ids: z.array(z.string().regex(/^[A-Z0-9_-]{1,50}$/)).min(1).max(3),
  months: z.number().int().min(2).max(60).default(24),
  aggregation: z.enum(["mean", "last"]).default("mean"),
  transform: z.enum(["levels", "index_100", "year_over_year", "month_over_month"]).default("levels"),
});

export async function fetchCanvasValuation(args: Record<string, unknown>) {
  const params = new URLSearchParams();
  for (const [name, value] of Object.entries(args)) {
    if ((typeof value !== "string" && typeof value !== "number") || !String(value).trim()) {
      throw new Error("비어 있는 가정을 입력한 뒤 다시 계산하세요.");
    }
    params.set(name, String(value));
  }
  try {
    return await request(`${runtime}/research-canvas/data/valuation?${params}`);
  } catch (error) {
    if (error instanceof CanvasRequestError && error.status === 422) {
      throw new Error("가정의 입력 범위를 확인하세요. 예측 기간은 1~30년이며 할인율은 양수여야 합니다.");
    }
    throw error;
  }
}

export function fetchFredMonthlyComparison(args: Record<string, unknown>) {
  const { series_ids, months, aggregation, transform } = monthlyComparisonRequest.parse(args);
  const params = new URLSearchParams({ months: String(months), aggregation, transform });
  for (const series of series_ids) params.append("series_ids", series);
  return request(`${runtime}/research-canvas/data/fred-monthly-comparison?${params}`);
}

const derivedSeriesRequest = z.strictObject({
  numerator_provider: z.enum(["fred", "yahoo"]).default("fred"),
  numerator_id: z.string().regex(/^[A-Za-z0-9.^=_-]{1,50}$/),
  denominator_provider: z.enum(["fred", "yahoo"]).nullable().optional(),
  denominator_id: z.string().regex(/^[A-Za-z0-9.^=_-]{1,50}$/).nullable().optional(),
  operation: z.enum(["level", "ratio", "percent_ratio", "spread"]).default("percent_ratio"),
  frequency: z.enum(["quarterly", "monthly", "weekly"]).default("quarterly"),
  aggregation: z.enum(["last", "mean"]).default("last"),
  lookback_years: z.number().int().min(3).max(60).default(25),
  standardization: z.enum(["full_sample_zscore", "rolling_zscore", "detrended_zscore", "none"]).default("full_sample_zscore"),
  rolling_periods: z.number().int().min(4).max(120).nullable().optional(),
  allow_index_proxy: z.boolean().default(false),
});

export function fetchDerivedSeries(args: Record<string, unknown>) {
  const parsed = derivedSeriesRequest.parse(args);
  const params = new URLSearchParams({
    numerator_provider: parsed.numerator_provider,
    numerator_id: parsed.numerator_id,
    operation: parsed.operation,
    frequency: parsed.frequency,
    aggregation: parsed.aggregation,
    lookback_years: String(parsed.lookback_years),
    standardization: parsed.standardization,
    allow_index_proxy: String(parsed.allow_index_proxy),
  });
  if (parsed.denominator_provider) params.set("denominator_provider", parsed.denominator_provider);
  if (parsed.denominator_id) params.set("denominator_id", parsed.denominator_id);
  if (parsed.rolling_periods != null) params.set("rolling_periods", String(parsed.rolling_periods));
  return request(`${runtime}/research-canvas/data/derived-series?${params}`);
}

export async function fetchResearchCanvasData(query: Query, signal?: AbortSignal) {
  if (query.type === "price") {
    const { type: _type, ...args } = query;
    void _type;
    const snapshot = await fetchTechnicalAnalysisChart({ ...args, schema_version: 2 }, signal, researchCanvasChartEndpoint);
    if (snapshot.error || !snapshot.bars.length) throw new Error(snapshot.error ?? "표시할 가격 데이터가 없습니다.");
    return snapshot;
  }
  const params = query.type === "sec" ? new URLSearchParams({ ticker: query.ticker }) : new URLSearchParams({ series: query.series });
  const overview = query.type === "sec" && query.overview === true;
  if (overview) params.set("overview", "true");
  const parsed = z.object({
    source: z.string().optional(), asOf: z.string().optional(), status: z.string().optional(),
    rows: z.array(z.unknown()), annualFinancials: z.array(z.unknown()).optional(), error: z.string().optional(),
  }).passthrough().parse(await request(`${runtime}/research-canvas/data/${query.type}?${params}`, { signal }));
  if (parsed.error || (!parsed.rows.length && !(query.type === "sec" && parsed.annualFinancials?.length) && !(overview && parsed.status === "unavailable"))) throw new Error(parsed.error ?? "표시할 데이터가 없습니다.");
  return parsed;
}
export function fetchKospiMdd() {
  return request(`${runtime}/research-canvas/data/kospi-mdd`);
}

export async function searchSymbols(q: string, signal: AbortSignal) {
  const symbols = z.array(z.object({ ticker: z.string(), name: z.string() }));
  const body = z.union([symbols, z.object({ items: symbols }), z.object({ symbols })])
    .parse(await request(`${runtime}/research-canvas/data/symbols?${new URLSearchParams({ q })}`, { signal }));
  return Array.isArray(body) ? body : "items" in body ? body.items : body.symbols;
}

const listing = z.object({
  id: z.string(), title: z.string(), topic: z.string(), listed: z.boolean(), imports: z.number(), updatedAt: z.string(),
  live: z.boolean().optional(),
});
const published = listing.extend({ snapshot: researchCanvasSnapshot });
const dashboardShare = listing.pick({ id: true, topic: true, listed: true });
const sharedDashboard = dashboardShare.extend({
  title: z.string(),
  updatedAt: z.string(),
  revision: z.number().int().nonnegative(),
  snapshot: researchCanvasSnapshot,
});
export type Listing = z.infer<typeof listing>;
export type Published = z.infer<typeof published>;
export type Owned = Listing;

export async function listCanvases(signal: AbortSignal, params?: { cursor: string } | { id: string }) {
  const query = params ? `?${new URLSearchParams(params)}` : "";
  return z.object({
    items: canvasSummary.array(),
    nextCursor: z.string().nullish(),
    threadId: z.string().optional(),
  }).parse(await request(`/api/research-canvas/threads${query}`, { signal }));
}
export async function listOwnedShares(signal: AbortSignal) {
  return z.object({ items: listing.array() }).parse(
    await request("/api/research-canvas/owners", { signal }),
  ).items;
}
export type DashboardShare = z.infer<typeof dashboardShare>;
export type SharedDashboard = z.infer<typeof sharedDashboard>;

function json(method: string, body: unknown): RequestInit {
  return { method, headers: { "content-type": "application/json" }, body: JSON.stringify(body) };
}
function dashboardSharePath(threadId: string) {
  return `/api/research-canvas/dashboards/${encodeURIComponent(threadId)}/share`;
}
export function sharedDashboardPath(shareId: string) {
  return `/research-canvas/share/${encodeURIComponent(shareId)}`;
}
export async function getDashboardShare(threadId: string, signal?: AbortSignal) {
  return dashboardShare.nullable().parse(await request(dashboardSharePath(threadId), { signal }));
}
export async function saveDashboardShare(threadId: string, settings: Pick<DashboardShare, "topic" | "listed">, signal?: AbortSignal) {
  return dashboardShare.parse(await request(dashboardSharePath(threadId), { ...json("PUT", settings), signal }));
}
export async function revokeDashboardShare(threadId: string, signal?: AbortSignal) {
  await request(dashboardSharePath(threadId), { method: "DELETE", signal });
}
export async function getSharedDashboard(shareId: string, signal?: AbortSignal) {
  return sharedDashboard.parse(await request(`/api/research-canvas/shared/${encodeURIComponent(shareId)}`, { signal }));
}
export async function listShares(q: string, topic: string, sort: string, signal: AbortSignal, kind = "") {
  return z.object({ items: z.array(listing) }).parse(await request(`${shares}?${new URLSearchParams({ q, topic, sort, kind })}`, { signal })).items;
}
export async function getShare(id: string, signal?: AbortSignal) {
  return published.parse(await request(`${shares}/${encodeURIComponent(id)}`, { signal }));
}
export async function importShare(id: string) {
  return published.parse(await request(`${shares}/${encodeURIComponent(id)}/import`, { method: "POST" }));
}
export async function publishShare(title: string, topic: string, listed: boolean, snapshot: Snapshot) {
  return listing.partial().extend({ id: z.string() })
    .parse(await request(shares, json("POST", { title, topic, listed, snapshot: canonicalCanvasSnapshot(snapshot) })));
}
export async function updateShare(owner: Owned, patch: Pick<Owned, "title" | "topic" | "listed">) {
  await request(`${shares}/${encodeURIComponent(owner.id)}`, json("PATCH", patch));
}
export async function stopShare(owner: Owned) {
  await request(`${shares}/${encodeURIComponent(owner.id)}`, { method: "DELETE" });
}

export function fetchCommodityPrices(args: Record<string, unknown>) {
  const { series, count, indexed } = z.object({
    series: z.string().min(1).max(48),
    count: z.number().int().min(2).max(120),
    indexed: z.boolean(),
  }).parse(args);
  const params = new URLSearchParams({ series, count: String(count), indexed: String(indexed) });
  return request(`${runtime}/research-canvas/data/commodity-prices?${params}`);
}
