import { canvasGridBlocks, canvasStatements, moveCanvasBlock, type CanvasDropPosition } from "./canvas-program";
import { orderedCanvasGridIds, reorderCanvasGrid } from "./canvas-grid";
import type { Block, Snapshot } from "./research-canvas";

export type CanvasDrop = { id?: string; position: CanvasDropPosition };
export type CanvasDropPlan = { drop: CanvasDrop; marker: CanvasDrop; layouts?: Map<string, Block["layout"]> };
export type CanvasPoint = { x: number; y: number };

type DropRect = Pick<DOMRect, "top" | "bottom" | "height" | "left" | "right" | "width">;

export function canvasDropPosition(rect: DropRect, point: CanvasPoint, nestable: boolean): CanvasDropPosition {
  // Keep the corners vertical and reserve the middle even on compact targets.
  const edge = Math.min(32, rect.height * .22);
  if (point.y <= rect.top + edge) return "before";
  if (point.y >= rect.bottom - edge) return "after";
  const side = Math.min(80, rect.width * .2);
  if (point.x <= rect.left + side) return "left";
  if (point.x >= rect.right - side) return "right";
  return nestable ? "inside" : point.y < rect.top + rect.height / 2 ? "before" : "after";
}

function planSiblingDrop(snapshot: Snapshot, source: Block, target: Block, drop: CanvasDrop, grid: Block[], horizontal: boolean): CanvasDropPlan | undefined {
  const before = horizontal ? "left" : "before", after = horizontal ? "right" : "after";
  const siblings = grid.filter(block => block.parentId === source.parentId);
  const ids = orderedCanvasGridIds(siblings);
  const insertion = ids.indexOf(target.id) + Number(drop.position === after);
  const index = insertion - Number(ids.indexOf(source.id) < insertion);
  const layouts = reorderCanvasGrid(grid, source.id, index);
  if (!layouts) return;
  const ordered = orderedCanvasGridIds(siblings.map(block => ({ ...block, layout: layouts.get(block.id)! })));
  const at = ordered.indexOf(source.id);
  const previous = ordered[at - 1], next = ordered[at + 1];
  // Fixed slots can redirect a drop. Advertise its actual adjacent boundary.
  const adjacent = drop.position === before ? next === target.id : previous === target.id;
  const marker: CanvasDrop = adjacent ? drop : previous && snapshot.blocks.find(block => block.id === previous)?.pinned
    ? { id: previous, position: after }
    : next ? { id: next, position: before } : { id: previous, position: after };
  return { drop, marker, layouts };
}

export function planCanvasDrop(snapshot: Snapshot, sourceId: string, drop: CanvasDrop, nestable: ReadonlySet<string>, grid = canvasGridBlocks(snapshot)): CanvasDropPlan | undefined {
  const source = snapshot.blocks.find(block => block.id === sourceId);
  const target = snapshot.blocks.find(block => block.id === drop.id);
  if (!source || source.pinned || source.id === drop.id || (drop.id && !target)) return;
  for (let parent = target; parent; parent = snapshot.blocks.find(block => block.id === parent?.parentId)) {
    if (parent.id === sourceId) return;
  }
  if (drop.position === "inside" && target && !nestable.has(target.id)) return;
  if (!target && drop.position !== "inside") return;

  const from = grid.find(block => block.id === sourceId);
  const to = grid.find(block => block.id === target?.id);
  if (!from) return;
  if (drop.position === "above" || drop.position === "below") {
    drop = { id: drop.id, position: drop.position === "above" ? "before" : "after" };
  }
  const marker: CanvasDrop = target ? drop : { position: "after" };
  if (to && target && drop.position !== "inside") {
    const owner = snapshot.blocks.find(block => block.id === target.parentId)?.declaration ?? "root";
    const inRow = /^Row\s*\(/.test(canvasStatements(snapshot.program ?? "").get(owner) ?? "");
    const horizontal = drop.position === "left" || drop.position === "right";
    if (from.parentId === to.parentId && horizontal === inRow) {
      return planSiblingDrop(snapshot, from, to, drop, grid, horizontal);
    }
    if (!horizontal && inRow) {
      const position = drop.position === "before" ? "above" : "below";
      drop = { id: target.id, position };
    }
  }
  // Validate structural previews with the same pin, capacity and no-op rules as the commit.
  if (moveCanvasBlock(snapshot, sourceId, drop.id, drop.position) === snapshot) return;
  return { drop, marker };
}
