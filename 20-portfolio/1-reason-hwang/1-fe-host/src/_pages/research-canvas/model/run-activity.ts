import { z } from "zod/v4";

export const canvasStatusEvent = z.object({ type: z.literal("status"), message: z.string() });
export const canvasToolEvent = z.object({
  type: z.literal("tool"), id: z.string(), name: z.string(),
  status: z.enum(["running", "success", "error"]),
});
export const canvasTodosEvent = z.object({
  type: z.literal("todos"),
  todos: z.array(z.object({ content: z.string(), status: z.enum(["pending", "in_progress", "completed"]) })),
});
export const canvasActivityEvent = z.discriminatedUnion("type", [canvasStatusEvent, canvasToolEvent, canvasTodosEvent]);
export type CanvasActivity = z.infer<typeof canvasActivityEvent>;

export function recordCanvasActivity(activities: CanvasActivity[], event: CanvasActivity): CanvasActivity[] {
  if (event.type === "status") return [...activities, event];
  const index = activities.findIndex(item => event.type === "todos"
    ? item.type === "todos"
    : item.type === "tool" && item.id === event.id);
  if (index < 0) return [...activities, event];
  return activities.map((item, position) => position === index ? event : item);
}
