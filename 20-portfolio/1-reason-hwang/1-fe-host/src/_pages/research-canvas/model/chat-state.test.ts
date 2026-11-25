import { describe, expect, it } from "vitest";
import { canvasChatState } from "./chat-state";

describe("research canvas chat controls", () => {
  it("sends user-entered history and assumptions with their live controls", () => {
    const rows = [{ month: "2026-10-01", score: 2, observation: null }];
    expect(canvasChatState({ $a_history: { value: rows }, $b_assumptions: [{ eps: 3 }], $ticker: "TLT", $query: rows }))
      .toEqual({ $a_history: rows, $b_assumptions: [{ eps: 3 }], $ticker: "TLT" });
  });
  it("retains recent flat records within the byte limit", () => {
    const state = canvasChatState({ $a_history: [{ ignored: [{}] }, ...Array.from({ length: 100 }, (_, i) => ({ i, text: "가".repeat(100) }))] });
    const rows = state.$a_history as Record<string, unknown>[];
    expect(rows.at(-1)?.i).toBe(99);
    expect(rows.length).toBeLessThan(100);
    expect(rows[0].i).toBeGreaterThan(0);
  });
});
