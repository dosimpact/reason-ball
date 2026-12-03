import { describe, expect, it } from "vitest";
import { adjustCanvasGrid, gridLayouts } from "./canvas-grid";
import type { Block } from "./research-canvas";

type GridBlock = Pick<Block, "id" | "parentId" | "layout" | "pinned">;

function block(id: string, x = 0, y = 0, options: Partial<GridBlock> = {}): GridBlock {
  return { id, layout: { x, y, w: 12, h: 10 }, pinned: false, ...options };
}

describe("gridLayouts", () => {
  it("preserves explicit coordinates in separate parent grids", () => {
    const blocks = [block("parent", 0, 10), block("child", 0, 10, { parentId: "parent" }), block("peer", 12, 10)];
    expect(gridLayouts(blocks)).toEqual(new Map(blocks.map(({ id, layout }) => [id, layout])));
  });

  it("moves overlapping legacy blocks below a pinned sibling", () => {
    const blocks = [block("a"), block("fixed", 0, 0, { pinned: true }), block("b")];
    const layouts = gridLayouts(blocks);
    expect(layouts.get("fixed")).toEqual(blocks[1].layout);
    expect(layouts.get("a")?.y).toBe(10);
    expect(layouts.get("b")?.y).toBe(20);
    expect(blocks[0].layout.y).toBe(0);
  });

  it("places a restored overlap above the row limit when no space remains below it", () => {
    const layouts = gridLayouts([block("a", 0, 10_000), block("fixed", 0, 10_000, { pinned: true })]);
    expect(layouts.get("fixed")?.y).toBe(10_000);
    expect(layouts.get("a")?.y).toBe(0);
  });
});

describe("adjustCanvasGrid", () => {
  it("moves the target, pushes colliding siblings, and preserves nested placements", () => {
    const blocks = [
      block("a"), block("b", 12), block("c", 12, 10), block("child", 12, 0, { parentId: "a", pinned: true }),
    ];
    const layouts = adjustCanvasGrid(blocks, "a", { type: "move", columns: 99, rows: -2 });
    expect(layouts?.get("a")).toEqual({ x: 12, y: 0, w: 12, h: 10 });
    expect(layouts?.get("b")?.y).toBe(10);
    expect(layouts?.get("c")?.y).toBe(20);
    expect(layouts?.get("child")).toEqual(blocks[3].layout);
    expect(blocks[1].layout.y).toBe(0);
  });

  it("resizes a child within its own grid and respects size limits", () => {
    const blocks = [
      block("parent"), block("a", 0, 0, { parentId: "parent" }), block("b", 12, 0, { parentId: "parent" }),
    ];
    const layouts = adjustCanvasGrid(blocks, "a", { type: "resize", columns: 99, rows: -99 });
    expect(layouts?.get("a")).toEqual({ x: 0, y: 0, w: 24, h: 4 });
    expect(layouts?.get("b")?.y).toBe(4);
    expect(layouts?.get("parent")).toEqual(blocks[0].layout);
  });

  it("rejects adjustments to pinned panels and proposals intersecting pins", () => {
    const blocks = [block("a"), block("fixed", 12, 0, { pinned: true })];
    expect(adjustCanvasGrid(blocks, "a", { type: "move", columns: 1, rows: 0 })).toBeUndefined();
    expect(adjustCanvasGrid(blocks, "a", { type: "resize", columns: 1, rows: 0 })).toBeUndefined();
    expect(adjustCanvasGrid(blocks, "fixed", { type: "move", columns: 0, rows: 20 })).toBeUndefined();
    expect(adjustCanvasGrid(blocks, "fixed", { type: "resize", columns: 0, rows: 20 })).toBeUndefined();
  });

  it("rejects a cascade that would exceed the row limit", () => {
    const blocks = [block("a", 0, 9990), block("b", 0, 10_000)];
    expect(adjustCanvasGrid(blocks, "a", { type: "move", columns: 0, rows: 10 })).toBeUndefined();
  });
});
