import { afterEach, describe, expect, it, vi } from "vitest";
import { readCanvases } from "./storage";

const draft = { id: "legacy", title: "기존 작업본", blocks: [], conversation: [] };

describe("recent canvas recovery", () => {
  afterEach(() => vi.unstubAllGlobals());

  it.each([
    ["{", ["legacy"]],
    ["{}", ["legacy"]],
    ["[{}]", ["legacy"]],
    ["[]", []],
    [JSON.stringify([{}, { ...draft, id: "current" }]), ["current"]],
  ] as const)("reads a valid list when the current cache is %s", (current, expected) => {
    const values = new Map([["research-canvas-v1", current], ["analysis-desk-v1", JSON.stringify([draft])]]);
    vi.stubGlobal("localStorage", { getItem: (key: string) => values.get(key) ?? null });
    expect(readCanvases().map(item => item.id)).toEqual(expected);
  });
});
