import { Client } from "@langchain/langgraph-sdk";
import { z } from "zod/v4";
import { withBase, fetchTechnicalAnalysisChart, withQueryDeadline } from "@/shared/ui/intelligent-ui";
import { researchCanvasBlockDraft, researchCanvasSnapshot, type Draft, type Query, type Snapshot } from "../model/research-canvas";

const runtime = "/api/fastapi-langgraph";
const graphId = "research_canvas_agent";
const shares = "/api/research-canvas/shares";
export const researchCanvasChartEndpoint = `${runtime}/technical-analysis/chart`;
export const researchCanvasCatalogEndpoint = `${runtime}/technical-analysis/catalog`;
export function researchCanvasClient() {
  return new Client({ apiUrl: new URL(withBase(runtime), window.location.origin).href });
}
export async function createThread(client: Client, signal?: AbortSignal) {
  const thread = await client.threads.create({ graphId, metadata: { graph_id: graphId }, signal });
  return thread.thread_id;
}

const researchCanvasEvent = z.discriminatedUnion("type", [
  z.object({ type: z.literal("status"), message: z.string() }),
  z.object({ type: z.literal("block"), block: researchCanvasBlockDraft }),
  z.object({ type: z.literal("error"), message: z.string() }),
  z.object({ type: z.literal("answer"), message: z.string() }),
  z.object({ type: z.literal("done"), message: z.string().optional(), answer: z.string().optional() }),
]);

type CanvasContext = Draft & { x: number; y: number; w: number; h: number };
type ChatEntry = { role: "user" | "assistant"; text: string };

export async function runResearchCanvas({
  client, threadId, question, ticker, blocks, quote, canvas, selectedIds, history, contextMode, signal, onStatus, onRun, onBlock,
}: {
  client: Client; threadId: string; question: string; ticker: string; blocks?: Draft[];
  canvas?: CanvasContext[]; selectedIds?: string[]; history?: ChatEntry[]; contextMode?: "auto" | "answer";
  quote?: { id: string; text: string }; signal: AbortSignal; onStatus: (status: string) => void; onRun: (run: string) => void; onBlock: (block: Draft) => void;
}) {
  const result: Draft[] = [];
  let answer: string | undefined;
  let done: Extract<z.infer<typeof researchCanvasEvent>, { type: "done" }> | undefined;
  for await (const event of client.runs.stream(threadId, graphId, {
    input: {
      question, ticker: ticker || null, blocks: blocks ?? null, quote: quote ?? null,
      canvas: canvas ?? null, selectedIds: selectedIds ?? null, history: history ?? null, contextMode: contextMode ?? null,
    },
    streamMode: ["custom"], signal, onDisconnect: "cancel", onRunCreated: run => onRun(run.run_id),
  })) {
    if (event.event === "error") {
      const data = event.data as { message?: string };
      throw new Error(data.message ?? "리서치 캔버스 실행에 실패했습니다.");
    }
    if (event.event !== "custom") continue;
    const message = researchCanvasEvent.parse(event.data);
    if (message.type === "status") onStatus(message.message);
    if (message.type === "block") {
      result.push(message.block);
      onBlock(message.block);
    }
    if (message.type === "answer") answer = message.message;
    if (message.type === "done") done = message;
    if (message.type === "error") throw new Error(message.message);
  }
  if (!done) throw new Error("리서치 캔버스 실행이 완료되기 전에 연결이 종료되었습니다.");
  return { blocks: result, answer: done.answer ?? answer ?? done.message };
}

async function request(path: string, init?: RequestInit): Promise<unknown> {
  return withQueryDeadline(async signal => {
    const response = await fetch(withBase(path), { cache: "no-store", ...init, signal });
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      throw new Error(typeof body?.detail === "string" ? body.detail : `요청에 실패했습니다 (${response.status}).`);
    }
    return response.status === 204 ? null : response.json();
  }, init?.signal ?? undefined);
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
  const parsed = z.object({
    source: z.string().optional(), asOf: z.string().optional(), status: z.string().optional(),
    rows: z.array(z.unknown()), error: z.string().optional(),
  }).passthrough().parse(await request(`${runtime}/research-canvas/data/${query.type}?${params}`, { signal }));
  if (parsed.error || !parsed.rows.length) throw new Error(parsed.error ?? "표시할 데이터가 없습니다.");
  return parsed;
}
export async function searchSymbols(q: string, signal: AbortSignal) {
  const symbols = z.array(z.object({ ticker: z.string(), name: z.string() }));
  const body = z.union([symbols, z.object({ items: symbols }), z.object({ symbols })])
    .parse(await request(`${runtime}/research-canvas/data/symbols?${new URLSearchParams({ q })}`, { signal }));
  return Array.isArray(body) ? body : "items" in body ? body.items : body.symbols;
}

const listing = z.object({
  id: z.string(), title: z.string(), topic: z.string(), listed: z.boolean(), imports: z.number(), updatedAt: z.string(),
});
const published = listing.extend({ snapshot: researchCanvasSnapshot });
export type Listing = z.infer<typeof listing>;
export type Published = z.infer<typeof published>;
export type Owned = Listing & { ownerToken: string };

function json(method: string, body: unknown, ownerToken?: string): RequestInit {
  return { method, headers: { "content-type": "application/json", ...(ownerToken ? { Authorization: `Bearer ${ownerToken}` } : {}) }, body: JSON.stringify(body) };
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
  return listing.partial().extend({ id: z.string(), ownerToken: z.string() })
    .parse(await request(shares, json("POST", { title, topic, listed, snapshot })));
}
export async function updateShare(owner: Owned, patch: Pick<Owned, "title" | "topic" | "listed">) {
  await request(`${shares}/${encodeURIComponent(owner.id)}`, json("PATCH", patch, owner.ownerToken));
}
export async function stopShare(owner: Owned) {
  await request(`${shares}/${encodeURIComponent(owner.id)}`, { method: "DELETE", headers: { Authorization: `Bearer ${owner.ownerToken}` } });
}
