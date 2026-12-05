import { z } from "zod/v4";

export const canvasStatusEvent = z.object({ type: z.literal("status"), message: z.string() });
export const canvasToolEvent = z.object({
  type: z.literal("tool"), id: z.string(), name: z.string(),
  status: z.enum(["running", "success", "error"]),
  secPilot: z.object({
    generationId: z.string(), mode: z.enum(["A", "B", "C"]),
    counts: z.record(z.string(), z.number()), seeds: z.array(z.string()),
    rankedEvidenceIds: z.array(z.string()),
  }).optional(),
});
export const canvasTodosEvent = z.object({
  type: z.literal("todos"),
  todos: z.array(z.object({ content: z.string(), status: z.enum(["pending", "in_progress", "completed"]) })),
});
export const legacyReasoningSummaryId = "legacy-reasoning-summary";
export const canvasReasoningSummaryEvent = z.object({
  type: z.literal("reasoning_summary"),
  id: z.string().default(legacyReasoningSummaryId),
  summary: z.string().refine(summary => Array.from(summary).length <= 12_000),
});
export const canvasActivityEvent = z.discriminatedUnion("type", [
  canvasStatusEvent, canvasToolEvent, canvasTodosEvent, canvasReasoningSummaryEvent,
]);
export type CanvasActivity = z.infer<typeof canvasActivityEvent>;

export function recordCanvasActivity(activities: CanvasActivity[], event: CanvasActivity): CanvasActivity[] {
  if (event.type === "status") return [...activities, event];
  const index = activities.findIndex(item => {
    if (item.type !== event.type) return false;
    return "id" in item && "id" in event ? item.id === event.id : true;
  });
  if (index < 0) return [...activities, event];
  return activities.map((item, position) => position === index ? event : item);
}
