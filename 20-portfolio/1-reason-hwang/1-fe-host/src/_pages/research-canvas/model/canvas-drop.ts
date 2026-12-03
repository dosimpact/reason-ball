import { canvasGridBlocks, type CanvasDropPosition } from "./canvas-program";
import { orderedCanvasGridIds, reorderCanvasGrid } from "./canvas-grid";
import type { Block, Snapshot } from "./research-canvas";

export type CanvasDrop = { id?: string; position: CanvasDropPosition };
export type CanvasDropPlan = { drop: CanvasDrop; marker: CanvasDrop; layouts?: Map<string, Block["layout"]> };
export type CanvasPoint = { x: number; y: number };

export function canvasDropPosition(rect: { top: number; bottom: number; height: number }, y: number, nestable: boolean): CanvasDropPosition {
  const edge = Math.min(32, Math.max(12, rect.height * .22));
  if (y <= rect.top + edge) return "before";
  if (y >= rect.bottom - edge) return "after";
  return nestable ? "inside" : y < rect.top + rect.height / 2 ? "before" : "after";
}

export function planCanvasDrop(snapshot: Snapshot, sourceId: string, drop: CanvasDrop, nestable: ReadonlySet<string>): CanvasDropPlan | undefined {
  const source = snapshot.blocks.find(block => block.id === sourceId);
  const target = snapshot.blocks.find(block => block.id === drop.id);
  if (!source || source.pinned || source.id === drop.id || (drop.id && !target)) return;
  for (let parent = target; parent; parent = snapshot.blocks.find(block => block.id === parent?.parentId)) {
    if (parent.id === sourceId) return;
  }
  if (drop.position === "inside" && target && !nestable.has(target.id)) return;
  if (!target && drop.position !== "inside") return;

  const grid = canvasGridBlocks(snapshot);
  const from = grid.find(block => block.id === sourceId)!;
  const to = grid.find(block => block.id === target?.id);
  if (to && from.parentId === to.parentId && drop.position !== "inside") {
    const ids = orderedCanvasGridIds(grid.filter(block => block.parentId === from.parentId));
    const insertion = ids.indexOf(to.id) + Number(drop.position === "after");
    const index = insertion - Number(ids.indexOf(sourceId) < insertion);
    const layouts = reorderCanvasGrid(grid, sourceId, index);
    if (!layouts) return;
    const ordered = orderedCanvasGridIds(grid.filter(block => block.parentId === from.parentId)
      .map(block => ({ ...block, layout: layouts.get(block.id)! })));
    const at = ordered.indexOf(sourceId);
    const previous = ordered[at - 1], next = ordered[at + 1];
    // Fixed slots can redirect a drop. Advertise its actual adjacent boundary.
    const adjacent = drop.position === "before" ? next === to.id : previous === to.id;
    const marker = adjacent ? drop : previous && snapshot.blocks.find(block => block.id === previous)?.pinned
      ? { id: previous, position: "after" as const }
      : next ? { id: next, position: "before" as const } : { id: previous, position: "after" as const };
    return { drop, marker, layouts };
  }
  return { drop, marker: target ? drop : { position: "after" } };
}
