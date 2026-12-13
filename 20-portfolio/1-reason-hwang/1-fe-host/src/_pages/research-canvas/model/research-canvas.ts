import { z } from "zod/v4";
import { researchCanvasSnapshot, researchCanvasBlockDraft, researchCanvasProgram, researchCanvasQuery } from "@/shared/lib/research-canvas-snapshot";
import { canvasActivityEvent, canvasReasoningSummaryEvent, legacyReasoningSummaryId } from "./run-activity";
import { canonicalCanvasSnapshot } from "./canvas-program";
import { MAX_CANVAS_REFERENCES } from "./canvas-selection";
export { researchCanvasSnapshot, researchCanvasBlockDraft, researchCanvasQuery };

const researchCanvasTurn = z.preprocess(value => {
  if (!value || typeof value !== "object") return value;
  const { answerProgram, answerState, ...turn } = value as Record<string, unknown>;
  return { inlineChatProgram: answerProgram, inlineChatState: answerState, ...turn };
}, z.object({
  id: z.string().optional(), question: z.string(), answer: z.string().optional(),
  reasoningSummary: canvasReasoningSummaryEvent.shape.summary.optional(),
  inlineChatProgram: researchCanvasProgram.optional(), inlineChatState: z.record(z.string(), z.unknown()).optional(),
  selectedBlocks: z.array(z.object({ id: z.string(), title: z.string() })).max(MAX_CANVAS_REFERENCES).optional(),
  status: z.enum(["pending", "complete", "failed", "cancelled"]).optional(),
  error: z.string().optional(), activities: z.array(canvasActivityEvent).optional(),
}).transform(({ reasoningSummary, ...turn }) => {
  if (!reasoningSummary?.trim() || turn.activities?.some(item => item.type === "reasoning_summary")) return turn;
  return {
    ...turn,
    activities: [...(turn.activities ?? []), {
      type: "reasoning_summary" as const, id: legacyReasoningSummaryId, summary: reasoningSummary,
    }],
  };
}));

export const researchCanvasDocument = researchCanvasSnapshot.safeExtend({
  id: z.string(), title: z.string(), threadId: z.string().optional(),
  conversation: z.array(researchCanvasTurn),
});
export type ResearchCanvas = z.infer<typeof researchCanvasDocument>;
export type Snapshot = z.infer<typeof researchCanvasSnapshot>;
export type Block = Snapshot["blocks"][number];
export type Draft = z.infer<typeof researchCanvasBlockDraft>;
export type Query = z.infer<typeof researchCanvasQuery>;

export function createResearchCanvas(snapshot?: Snapshot, title = "새 캔버스"): ResearchCanvas {
  return canonicalCanvasSnapshot({ blocks: [], ...snapshot, id: crypto.randomUUID(), title, conversation: [] });
}

export function snapshotResearchCanvas(canvas: ResearchCanvas): Snapshot {
  const { ticker, blocks, program, state, queryData } = canvas;
  return canonicalCanvasSnapshot({ ticker, blocks, program, state, queryData });
}

export function linkedQuery(query: Query, ticker: string): Query {
  return ticker && query.type !== "fred" ? { ...query, ticker } : query;
}

function stableArgs(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(stableArgs);
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).sort(([a], [b]) => a.localeCompare(b)).map(([key, child]) => [key, stableArgs(child)]));
  }
  return value;
}

export function canvasQueryKey(tool: string, args: Record<string, unknown>): string {
  return `${tool}:${JSON.stringify(stableArgs(args))}`;
}
