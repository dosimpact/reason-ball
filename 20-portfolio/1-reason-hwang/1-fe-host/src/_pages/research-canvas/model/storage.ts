import { z } from "zod/v4";
import type { ResearchCanvas } from "./research-canvas";

// The server supplies the authenticated user's index. Documents stay in memory
// only while open, and a rejected read never falls back to a previous user.
export const canvasSummary = z.object({
  id: z.string(), threadId: z.string(), title: z.string(),
});
export type CanvasSummary = z.infer<typeof canvasSummary>;

export function rememberCanvas(items: CanvasSummary[], document: ResearchCanvas, promote = false) {
  if (!document.threadId) return items;
  const summary = canvasSummary.parse(document);
  if (promote) return [summary, ...items.filter(item => item.threadId !== summary.threadId)];

  // Reads and non-chat edits preserve server order, including links outside the loaded pages.
  const index = items.findIndex(item => item.threadId === summary.threadId);
  if (index < 0 || (items[index].id === summary.id && items[index].title === summary.title)) return items;
  return items.with(index, summary);
}
