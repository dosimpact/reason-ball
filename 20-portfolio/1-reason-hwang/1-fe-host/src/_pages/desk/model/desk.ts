import { z } from "zod/v4";
import { deskSnapshot, deskBlockDraft, deskQuery } from "@/shared/lib/desk-snapshot";
export { deskSnapshot, deskBlockDraft, deskQuery };

export const deskDocument = deskSnapshot.extend({
  id: z.string(), title: z.string(), threadId: z.string().optional(),
  conversation: z.array(z.object({
    id: z.string().optional(), question: z.string(), answer: z.string().optional(),
    status: z.enum(["pending", "complete", "failed", "cancelled"]).optional(),
    error: z.string().optional(),
  })),
});
export type Desk = z.infer<typeof deskDocument>;
export type Snapshot = z.infer<typeof deskSnapshot>;
export type Block = Snapshot["blocks"][number];
export type Draft = z.infer<typeof deskBlockDraft>;
export type Query = z.infer<typeof deskQuery>;

export function createDesk(snapshot?: Snapshot, title = "새 Desk"): Desk {
  return { ticker: "", blocks: [], ...snapshot, id: crypto.randomUUID(), title, conversation: [] };
}

export function snapshotDesk(desk: Desk): Snapshot {
  return { ticker: desk.ticker, blocks: desk.blocks };
}

export function appendBlocks(existing: Block[], incoming: Draft[]) {
  let bottom = existing.reduce((row, item) => Math.max(row, item.layout.y + item.layout.h), 0);
  const added = incoming.slice(0, 24 - existing.length).map((block, index) => {
    const wide = incoming.length === 1;
    const layout = { x: !wide && index % 2 ? 12 : 0, y: bottom, w: wide ? 24 : 12, h: 10 };
    if (wide || index % 2) bottom += layout.h;
    return { ...block, layout, pinned: false };
  });
  return [...existing, ...added];
}

export function replaceSelected(existing: Block[], selected: string[], incoming: Draft[]): Block[] {
  const changes = new Map(incoming.map(block => [block.id, block]));
  if (incoming.length !== selected.length || changes.size !== selected.length || selected.some(id => !changes.has(id))) {
    throw new Error("선택한 블록 전체의 수정 결과를 받지 못했습니다.");
  }
  return existing.map(block => {
    const replacement = changes.get(block.id);
    return replacement ? { ...replacement, id: block.id, layout: block.layout, pinned: block.pinned, linked: block.linked } : block;
  });
}

export function linkedQuery(query: Query, ticker: string): Query {
  return ticker && query.type !== "fred" ? { ...query, ticker } : query;
}
