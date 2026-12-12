import { z } from "zod/v4";
import type { ResearchCanvas } from "./research-canvas";

// The server supplies the authenticated user's index. Documents stay in memory
// only while open, and a rejected read never falls back to a previous user.
export const canvasSummary = z.object({
  id: z.string(), threadId: z.string(), title: z.string(),
});
export type CanvasSummary = z.infer<typeof canvasSummary>;

export function rememberCanvas(items: CanvasSummary[], document: ResearchCanvas) {
  if (!document.threadId) return items;
  const summary = canvasSummary.parse(document);
  return [summary, ...items.filter(item => item.threadId !== summary.threadId)];
}
