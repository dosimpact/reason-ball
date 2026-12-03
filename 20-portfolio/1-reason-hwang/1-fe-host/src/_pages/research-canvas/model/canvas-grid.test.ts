import { describe, expect, it } from "vitest";
import { canvasGridColumns, orderedCanvasGridIds, packCanvasGrid, reorderCanvasGrid } from "./canvas-grid";
import type { Block } from "./research-canvas";

type GridBlock = Pick<Block, "id" | "parentId" | "layout" | "pinned">;

function block(id: string, x = 0, y = 0, options: Partial<GridBlock> = {}): GridBlock {
  return { id, layout: { x, y, w: 8, h: 15 }, pinned: false, ...options };
}

function slot(x: number, y: number, w: number): Block["layout"] {
  return { x, y, w, h: 4 };
}

describe("canvasGridColumns", () => {
  it("defaults to one column and only accepts the supported numeric templates", () => {
    expect(canvasGridColumns(undefined)).toBe(1);
    expect(canvasGridColumns({ $researchCanvasColumns: "2" })).toBe(1);
    expect(canvasGridColumns({ $researchCanvasColumns: 3 })).toBe(1);
    expect(canvasGridColumns({ $researchCanvasColumns: 2 })).toBe(2);
  });
});

describe("packCanvasGrid", () => {
  it("packs legacy coordinates in stable row order and closes gaps", () => {
    const blocks = [block("b", 16, 50), block("a", 0, 50, { pinned: true }), block("c", 3, 100)];
    expect(orderedCanvasGridIds(blocks)).toEqual(["a", "b", "c"]);
    expect(packCanvasGrid(blocks, 1)).toEqual(new Map([
      ["a", slot(0, 0, 24)], ["b", slot(0, 4, 24)], ["c", slot(0, 8, 24)],
    ]));
    expect(packCanvasGrid(blocks, 2)).toEqual(new Map([
      ["a", slot(0, 0, 12)], ["b", slot(12, 0, 12)], ["c", slot(0, 4, 12)],
    ]));
    expect(blocks[0].layout).toEqual({ x: 16, y: 50, w: 8, h: 15 });
  });

  it("packs independent parent and slot scopes", () => {
    const blocks = [
      block("parent"), block("a", 11, 50, { parentId: "parent:slot-a" }),
      block("b", 12, 0, { parentId: "parent:slot-a" }), block("c", 12, 0, { parentId: "parent:slot-b" }),
    ];
    expect(packCanvasGrid(blocks, 2)).toEqual(new Map([
      ["parent", slot(0, 0, 12)], ["b", slot(0, 0, 12)], ["a", slot(12, 0, 12)], ["c", slot(0, 0, 12)],
    ]));
  });
});

describe("reorderCanvasGrid", () => {
  const blocks = [
    block("a"), block("pin", 0, 4, { pinned: true }), block("b", 0, 8), block("c", 0, 12),
    block("child", 0, 0, { parentId: "a" }),
  ];

  it("moves forward across a fixed ordinal and leaves other scopes independent", () => {
    const layout = reorderCanvasGrid(blocks, "a", 3, 2);
    expect(layout?.get("b")).toEqual(slot(0, 0, 12));
    expect(layout?.get("pin")).toEqual(slot(12, 0, 12));
    expect(layout?.get("c")).toEqual(slot(0, 4, 12));
    expect(layout?.get("a")).toEqual(slot(12, 4, 12));
    expect(layout?.get("child")).toEqual(slot(0, 0, 12));
  });

  it("moves on a pinned target in the direction of travel", () => {
    expect(reorderCanvasGrid(blocks, "a", 1, 1)?.get("a")).toEqual(slot(0, 8, 24));
    expect(reorderCanvasGrid(blocks, "c", 1, 1)?.get("c")).toEqual(slot(0, 0, 24));
  });

  it("rejects pinned, absent, invalid, and unchanged moves", () => {
    expect(reorderCanvasGrid(blocks, "pin", 0, 1)).toBeUndefined();
    expect(reorderCanvasGrid(blocks, "absent", 0, 1)).toBeUndefined();
    expect(reorderCanvasGrid(blocks, "a", Infinity, 1)).toBeUndefined();
    expect(reorderCanvasGrid(blocks, "a", 0, 1)).toBeUndefined();
  });
});
