import type { Block } from "./research-canvas";

export const CANVAS_GRID_COLUMNS = 24;
export const CANVAS_GRID_ROW_HEIGHT = 28;
export const CANVAS_GRID_GAP = 12;

const minSize = 4;
const maxHeight = 40;
const maxRow = 10_000;

type Layout = Block["layout"];
type GridBlock = Pick<Block, "id" | "parentId" | "layout" | "pinned">;
type GridAdjustment = { type: "move" | "resize"; columns: number; rows: number };

function overlaps(first: Layout, second: Layout): boolean {
  return first.x < second.x + second.w && first.x + first.w > second.x
    && first.y < second.y + second.h && first.y + first.h > second.y;
}

function placeBelow(layout: Layout, placed: readonly Layout[]): Layout {
  let position = layout;
  let collision = placed.find(previous => overlaps(position, previous));
  while (collision) {
    position = { ...layout, y: collision.y + collision.h };
    collision = placed.find(previous => overlaps(position, previous));
  }
  return position;
}

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value));
}

/** Restore each boundary's sibling grid while preserving valid saved positions. */
export function gridLayouts(blocks: readonly GridBlock[]): Map<string, Layout> {
  const layouts = new Map<string, Layout>();
  const siblings = new Map<string | undefined, Layout[]>();
  const ordered = [...blocks].sort((a, b) => Number(b.pinned) - Number(a.pinned) || a.layout.y - b.layout.y);
  for (const block of ordered) {
    const placed = siblings.get(block.parentId) ?? [];
    const preferred = placeBelow(block.layout, placed);
    // Old overlaps at the end of the grid can use open space above.
    const layout = preferred.y <= maxRow ? preferred : placeBelow({ ...block.layout, y: 0 }, placed);
    placed.push(layout);
    siblings.set(block.parentId, placed);
    layouts.set(block.id, layout);
  }
  return layouts;
}

export function adjustCanvasGrid(
  blocks: readonly GridBlock[],
  id: string,
  { type, columns, rows }: GridAdjustment,
): Map<string, Layout> | undefined {
  const target = blocks.find(block => block.id === id);
  if (!target || target.pinned || !Number.isFinite(columns) || !Number.isFinite(rows)) return;

  const layouts = gridLayouts(blocks);
  const original = layouts.get(id)!;
  const dx = Math.round(columns);
  const dy = Math.round(rows);
  const proposed: Layout = type === "move" ? {
    ...original,
    x: clamp(original.x + dx, 0, CANVAS_GRID_COLUMNS - original.w),
    y: clamp(original.y + dy, 0, maxRow),
  } : {
    ...original,
    w: clamp(original.w + dx, minSize, CANVAS_GRID_COLUMNS - original.x),
    h: clamp(original.h + dy, minSize, maxHeight),
  };
  if (proposed.x === original.x && proposed.y === original.y && proposed.w === original.w && proposed.h === original.h) return;

  const siblings = blocks.filter(block => block.id !== id && block.parentId === target.parentId);
  const pinned = siblings.filter(block => block.pinned).map(block => layouts.get(block.id)!);
  if (pinned.some(layout => overlaps(layout, proposed))) return;

  const placed = [...pinned, proposed];
  const movable = siblings.filter(block => !block.pinned).sort((a, b) => layouts.get(a.id)!.y - layouts.get(b.id)!.y);
  layouts.set(id, proposed);
  for (const block of movable) {
    const layout = placeBelow(layouts.get(block.id)!, placed);
    if (layout.y > maxRow) return;
    layouts.set(block.id, layout);
    placed.push(layout);
  }
  return layouts;
}
