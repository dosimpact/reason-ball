import { describe, expect, it } from "vitest";
import { indexCanvasProgram } from "./canvas-program";
import { canvasDropPosition, planCanvasDrop } from "./canvas-drop";

const snapshot = indexCanvasProgram({ ticker: "", blocks: [] }, [
  'root = Col([first, pin, second, parent, Text("별도 그룹"), separate])',
  'first = Card([Text("A")])', 'pin = Card([Text("fixed")])', 'second = Card([Text("B")])',
  'parent = Card([child])', 'child = Card([Text("nested")])', 'separate = Card([Text("C")])',
].join("\n"));
snapshot.blocks.find(block => block.declaration === "pin")!.pinned = true;
const id = (declaration: string) => snapshot.blocks.find(block => block.declaration === declaration)!.id;
const nestable = new Set([id("parent"), id("first"), id("second")]);

describe("canvas-wide drop planning", () => {
  it("distinguishes insertion lines from container interiors and leaf halves", () => {
    const rect = { top: 100, bottom: 300, height: 200 };
    expect(canvasDropPosition(rect, 104, true)).toBe("before");
    expect(canvasDropPosition(rect, 296, true)).toBe("after");
    expect(canvasDropPosition(rect, 170, true)).toBe("inside");
    expect(canvasDropPosition(rect, 170, false)).toBe("before");
    expect(canvasDropPosition(rect, 230, false)).toBe("after");
  });

  it("plans root/nested and separate-run moves as structural edits", () => {
    expect(planCanvasDrop(snapshot, id("first"), { id: id("parent"), position: "inside" }, nestable)?.layouts).toBeUndefined();
    expect(planCanvasDrop(snapshot, id("child"), { id: id("parent"), position: "before" }, nestable)?.drop.position).toBe("before");
    const split = planCanvasDrop(snapshot, id("first"), { id: id("separate"), position: "before" }, nestable);
    expect(split).toMatchObject({ drop: { id: id("separate"), position: "before" } });
    expect(split?.layouts).toBeUndefined();
    expect(planCanvasDrop(snapshot, id("child"), { position: "inside" }, nestable))
      .toMatchObject({ drop: { position: "inside" }, marker: { position: "after" } });
  });

  it("preserves fixed sibling slots and advertises the actual adjacent landing", () => {
    const plan = planCanvasDrop(snapshot, id("second"), { id: id("pin"), position: "before" }, nestable)!;
    expect(plan.layouts?.get(id("pin"))?.y).toBe(4);
    expect(plan.layouts?.get(id("second"))?.y).toBe(0);
    expect(plan.marker).toEqual({ id: id("pin"), position: "before" });
    expect(planCanvasDrop(snapshot, id("first"), { id: id("second"), position: "after" }, nestable)?.layouts?.get(id("first"))?.y).toBe(8);
  });

  it("rejects own subtree, pinned sources, unknown targets and leaves as parents", () => {
    expect(planCanvasDrop(snapshot, id("parent"), { id: id("child"), position: "after" }, nestable)).toBeUndefined();
    expect(planCanvasDrop(snapshot, id("pin"), { id: id("first"), position: "before" }, nestable)).toBeUndefined();
    expect(planCanvasDrop(snapshot, id("first"), { id: "missing", position: "inside" }, nestable)).toBeUndefined();
    expect(planCanvasDrop(snapshot, id("first"), { id: id("child"), position: "inside" }, nestable)).toBeUndefined();
    expect(planCanvasDrop(snapshot, id("first"), { id: id("first"), position: "inside" }, nestable)).toBeUndefined();
    expect(planCanvasDrop(snapshot, id("second"), { id: id("parent"), position: "before" }, nestable)).toBeUndefined();
  });
});
