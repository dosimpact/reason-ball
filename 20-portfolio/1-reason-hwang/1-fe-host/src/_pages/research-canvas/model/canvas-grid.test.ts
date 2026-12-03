import { describe, expect, it } from "vitest";
import { orderedCanvasGridIds, packCanvasGrid, reorderCanvasGrid } from "./canvas-grid";
import type { Block } from "./research-canvas";

type GridBlock = Pick<Block, "id" | "parentId" | "layout" | "pinned">;

function block(id: string, x = 0, y = 0, options: Partial<GridBlock> = {}): GridBlock {
  return { id, layout: { x, y, w: 8, h: 15 }, pinned: false, ...options };
}

function slot(y: number): Block["layout"] {
  return { x: 0, y, w: 24, h: 4 };
}

describe("packCanvasGrid", () => {
  it("packs legacy coordinates in stable row order and closes gaps", () => {
    const blocks = [block("b", 16, 50), block("a", 0, 50, { pinned: true }), block("c", 3, 100)];
    expect(orderedCanvasGridIds(blocks)).toEqual(["a", "b", "c"]);
    expect(packCanvasGrid(blocks)).toEqual(new Map([
      ["a", slot(0)], ["b", slot(4)], ["c", slot(8)],
    ]));
    expect(blocks[0].layout).toEqual({ x: 16, y: 50, w: 8, h: 15 });
  });

  it("packs independent parent and slot scopes", () => {
    const blocks = [
      block("parent"), block("a", 11, 50, { parentId: "parent:slot-a" }),
      block("b", 12, 0, { parentId: "parent:slot-a" }), block("c", 12, 0, { parentId: "parent:slot-b" }),
    ];
    expect(packCanvasGrid(blocks)).toEqual(new Map([
      ["parent", slot(0)], ["b", slot(0)], ["a", slot(4)], ["c", slot(0)],
    ]));
  });
});

describe("reorderCanvasGrid", () => {
  const blocks = [
    block("a"), block("pin", 0, 4, { pinned: true }), block("b", 0, 8), block("c", 0, 12),
    block("child", 0, 0, { parentId: "a" }),
  ];

  it("moves forward across a fixed ordinal and leaves other scopes independent", () => {
    const layout = reorderCanvasGrid(blocks, "a", 3);
    expect(layout?.get("b")).toEqual(slot(0));
    expect(layout?.get("pin")).toEqual(slot(4));
    expect(layout?.get("c")).toEqual(slot(8));
    expect(layout?.get("a")).toEqual(slot(12));
    expect(layout?.get("child")).toEqual(slot(0));
  });

  it("moves on a pinned target in the direction of travel", () => {
    expect(reorderCanvasGrid(blocks, "a", 1)?.get("a")).toEqual(slot(8));
    expect(reorderCanvasGrid(blocks, "c", 1)?.get("c")).toEqual(slot(0));
  });

  it("rejects pinned, absent, invalid, and unchanged moves", () => {
    expect(reorderCanvasGrid(blocks, "pin", 0)).toBeUndefined();
    expect(reorderCanvasGrid(blocks, "absent", 0)).toBeUndefined();
    expect(reorderCanvasGrid(blocks, "a", Infinity)).toBeUndefined();
    expect(reorderCanvasGrid(blocks, "a", 0)).toBeUndefined();
  });
});
