import type { Block } from "./research-canvas";

export type CanvasGridColumns = 1 | 2;

const persistedColumns = 24;
const slotHeight = 4;

type Layout = Block["layout"];
type GridBlock = Pick<Block, "id" | "parentId" | "layout" | "pinned">;

export function canvasGridColumns(state: Readonly<Record<string, unknown>> | undefined): CanvasGridColumns {
  return state?.$researchCanvasColumns === 2 ? 2 : 1;
}

function orderBlocks(blocks: readonly GridBlock[]): GridBlock[] {
  return [...blocks].sort((a, b) => a.layout.y - b.layout.y || a.layout.x - b.layout.x);
}

export function orderedCanvasGridIds(blocks: readonly GridBlock[]): string[] {
  return orderBlocks(blocks).map(block => block.id);
}

function packSiblings(siblings: readonly GridBlock[], columns: CanvasGridColumns, layouts: Map<string, Layout>) {
  const width = persistedColumns / columns;
  siblings.forEach(({ id }, index) => {
    layouts.set(id, {
      x: (index % columns) * width,
      y: Math.floor(index / columns) * slotHeight,
      w: width,
      h: slotHeight,
    });
  });
}

export function packCanvasGrid(blocks: readonly GridBlock[], columns: CanvasGridColumns): Map<string, Layout> {
  const groups = new Map<GridBlock["parentId"], GridBlock[]>();
  for (const block of blocks) {
    const group = groups.get(block.parentId) ?? [];
    group.push(block);
    groups.set(block.parentId, group);
  }
  const layouts = new Map<string, Layout>();
  for (const group of groups.values()) packSiblings(orderBlocks(group), columns, layouts);
  return layouts;
}

export function reorderCanvasGrid(
  blocks: readonly GridBlock[],
  id: string,
  targetIndex: number,
  columns: CanvasGridColumns,
): Map<string, Layout> | undefined {
  const target = blocks.find(block => block.id === id);
  if (!target || target.pinned || !Number.isInteger(targetIndex)) return;
  const siblings = orderBlocks(blocks.filter(block => block.parentId === target.parentId));
  const originalIndex = siblings.findIndex(block => block.id === id);
  const movable = siblings.filter(block => !block.pinned);
  const original = movable.findIndex(block => block.id === id);
  const position = Math.max(0, Math.min(targetIndex, siblings.length - 1));
  const preceding = siblings.slice(0, position).filter(block => !block.pinned).length;
  // A drop on a pinned slot continues in the drag direction to a movable slot.
  const next = Math.max(0, Math.min(
    movable.length - 1,
    preceding - Number(siblings[position].pinned && position < originalIndex),
  ));
  if (next === original) return;

  movable.splice(original, 1);
  movable.splice(next, 0, target);
  let movableIndex = 0;
  const reordered = siblings.map(block => block.pinned ? block : movable[movableIndex++]);
  const layouts = packCanvasGrid(blocks, columns);
  packSiblings(reordered, columns, layouts);
  return layouts;
}
