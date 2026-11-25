import { z } from "zod/v4";

export const canvasStatusEvent = z.object({ type: z.literal("status"), message: z.string() });
export const canvasToolEvent = z.object({
  type: z.literal("tool"), id: z.string(), name: z.string(),
  status: z.enum(["running", "success", "error"]),
});
export const canvasActivityEvent = z.discriminatedUnion("type", [canvasStatusEvent, canvasToolEvent]);
export type CanvasActivity = z.infer<typeof canvasActivityEvent>;

export function recordCanvasActivity(activities: CanvasActivity[], event: CanvasActivity): CanvasActivity[] {
  if (event.type === "status") return [...activities, event];
  const index = activities.findIndex(item => item.type === "tool" && item.id === event.id);
  if (index < 0) return [...activities, event];
  return activities.map((item, position) => position === index ? event : item);
}
