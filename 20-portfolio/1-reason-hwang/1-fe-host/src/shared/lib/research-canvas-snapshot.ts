import { z } from "zod/v4";
import { richTextDocumentSchema } from "./rich-text-document";

export const MAX_RESEARCH_CANVAS_BLOCKS = 100;
export const MAX_RESEARCH_CANVAS_PROGRAM_LENGTH = 256_000;
export const MAX_RESEARCH_CANVAS_LAYOUT_Y = 10_000;
export const RESEARCH_CANVAS_BLOCK_LIMIT_MESSAGE =
  `캔버스에는 블록을 ${MAX_RESEARCH_CANVAS_BLOCKS}개까지 배치할 수 있습니다.`;

type CanvasTickerFields = { ticker?: string; state?: Record<string, unknown> };

function tickerValue(input: unknown): string {
  const value = typeof input === "string" ? input.trim() : "";
  return /^[A-Za-z0-9.^=_-]{1,24}$/.test(value) ? value : "";
}

export function canvasCommonTicker(snapshot: CanvasTickerFields, frozen = false): string {
  const legacy = tickerValue(snapshot.ticker);
  const binding = snapshot.state?.$ticker;
  const saved = tickerValue(binding && typeof binding === "object" && "value" in binding ? binding.value : binding);
  // Editable drafts historically overrode the binding. Frozen results used the saved binding.
  return frozen ? saved || legacy : legacy || saved;
}

export function normalizeCanvasTicker<T extends CanvasTickerFields>(snapshot: T, frozen = false): T {
  const { ticker: legacy, ...document } = snapshot;
  const ticker = canvasCommonTicker(snapshot, frozen);
  if (legacy === undefined && snapshot.state?.$ticker === (ticker || undefined)) return snapshot;
  const state = { ...snapshot.state };
  if (ticker) state.$ticker = ticker;
  else delete state.$ticker;
  return { ...document, ...(snapshot.state !== undefined || ticker ? { state } : {}) } as T;
}

const ticker = z.string().trim().min(1).max(24);
export const researchCanvasQuery = z.discriminatedUnion("type", [
  z.object({ type: z.literal("price"), ticker, count: z.number().int().min(2).max(200), interval: z.enum(["1d", "1wk"]), instances: z.string() }),
  z.object({ type: z.literal("sec"), ticker, overview: z.literal(true).optional() }),
  z.object({ type: z.literal("fred"), series: z.string() }),
]);
const dimensions = z.object({
  x: z.number().int().min(0).max(23), y: z.number().int().min(0).max(MAX_RESEARCH_CANVAS_LAYOUT_Y),
  w: z.number().int().min(4).max(24), h: z.number().int().min(4).max(40),
}).refine(layout => layout.x + layout.w <= 24);
export const researchCanvasBlockDraft = z.object({
  id: z.string().min(1).max(100), title: z.string().min(1).max(200), program: z.string().min(1).max(60000),
  query: researchCanvasQuery.optional(), source: z.string().optional(), asOf: z.string().optional(),
  sourceUrl: z.url({ protocol: /^https?$/ }).optional(), analysisAt: z.string().optional(),
});
export const researchCanvasStatement = z.string().regex(/^[a-zA-Z_][\w]*$/).max(500);
export const researchCanvasPatchBlock = researchCanvasBlockDraft.omit({ id: true, program: true }).extend({
  statement: researchCanvasStatement,
});
export const researchCanvasProgram = z.string().min(1).max(MAX_RESEARCH_CANVAS_PROGRAM_LENGTH);
export const researchCanvasPatchEvent = z.object({
  type: z.literal("patch"), program: researchCanvasProgram, blocks: z.array(researchCanvasPatchBlock).max(MAX_RESEARCH_CANVAS_BLOCKS).optional(),
  selectedIds: z.array(z.string()).max(8).optional(),
  state: z.record(z.string().regex(/^\$[A-Za-z_]\w*$/), richTextDocumentSchema).optional(),
});
const researchCanvasBlock = researchCanvasBlockDraft.omit({ program: true }).extend({
  program: researchCanvasBlockDraft.shape.program.optional(),
  layout: dimensions, pinned: z.boolean(), linked: z.boolean().optional(), fetchedAt: z.string().optional(), data: z.unknown().optional(),
  state: z.record(z.string(), z.unknown()).optional(),
  declaration: researchCanvasStatement.optional(), parentId: z.string().min(1).max(100).optional(),
});
export const researchCanvasSnapshot = z.object({
  ticker: z.string().max(24).optional(), blocks: z.array(researchCanvasBlock).max(MAX_RESEARCH_CANVAS_BLOCKS)
    .refine(blocks => new Set(blocks.map(block => block.id)).size === blocks.length),
  program: researchCanvasProgram.optional(), state: z.record(z.string(), z.unknown()).optional(),
  queryData: z.record(z.string(), z.unknown()).optional(),
}).refine(snapshot => snapshot.program !== undefined || snapshot.blocks.every(block => block.program !== undefined), {
  message: "Legacy blocks must supply their OpenUI program",
});
