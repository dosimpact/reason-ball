import type { Client } from "@langchain/langgraph-sdk";
import { afterEach, describe, expect, it, vi } from "vitest";
import { researchCanvasDocument } from "../model/research-canvas";
import { recordCanvasActivity, type CanvasActivity } from "../model/run-activity";
import { recoverCanvasRun, runResearchCanvas } from "./research-canvas";

describe("research canvas run activity", () => {
  it("keeps tool, todo, and reasoning updates in their original activity positions", async () => {
    const first = { type: "todos", todos: [{ content: "Review filings", status: "pending" }] } as const;
    const last = { type: "todos", todos: [{ content: "Review filings", status: "completed" }] } as const;
    const started = { id: "filings-1", name: "SEC 공시 조회", status: "running" };
    const finished = { ...started, status: "success" };
    const status = { type: "status", message: "자료를 찾고 있습니다." };
    const firstSummary = { type: "reasoning_summary", id: "reasoning-1", summary: "공시를 확인합니다." };
    const updatedSummary = { ...firstSummary, summary: "공시를 확인합니다. 비교 기간을 검토합니다." };
    const secondSummary = { type: "reasoning_summary", id: "reasoning-2", summary: "공시의 지표를 비교했습니다." };
    const messages = [status, first, firstSummary, { ...status, activity: started }, last, updatedSummary,
      { ...status, activity: finished }, secondSummary, { type: "done", answer: "확인했습니다." }];
    const stream = vi.fn(async function* () {
      for (const data of messages) yield { event: "custom", data };
    });
    const client = { runs: { stream } } as unknown as Client;
    let activities: CanvasActivity[] = [];

    const result = await runResearchCanvas({
      client, threadId: "thread-1", question: "공시를 검토해 주세요.", expectedRevision: 1, turnId: "turn-1",
      signal: new AbortController().signal, onRun: vi.fn(), onPatch: vi.fn(),
      onActivity: event => { activities = recordCanvasActivity(activities, event); },
    });

    expect(result.answer).toBe("확인했습니다.");
    expect(activities).toEqual([
      status, last, updatedSummary, { type: "tool", ...finished }, secondSummary,
    ]);
    const turn = researchCanvasDocument.shape.conversation.element.parse({
      id: "turn-1", question: "공시를 검토해 주세요.", status: "complete", activities,
    });
    expect(turn.activities).toEqual(activities);
  });

  it("restores a legacy summary as one activity and prefers a saved summary activity", () => {
    const legacy = { question: "공시를 검토해 주세요.", reasoningSummary: "이전 공시 요약" };
    const status = { type: "status", message: "공시를 찾았습니다." };
    const parse = researchCanvasDocument.shape.conversation.element.parse;
    const restored = parse({ ...legacy, activities: [status] });
    expect(restored.activities).toEqual([
      status, { type: "reasoning_summary", id: "legacy-reasoning-summary", summary: legacy.reasoningSummary },
    ]);
    expect(restored).not.toHaveProperty("reasoningSummary");
    expect(parse({ ...legacy, activities: [{ type: "reasoning_summary", summary: legacy.reasoningSummary }] }).activities)
      .toEqual(restored.activities?.slice(1));
    const canonical = { type: "reasoning_summary", id: "reasoning-1", summary: "새 공시 요약" };
    expect(parse({ ...legacy, activities: [canonical, status] }).activities).toEqual([canonical, status]);
  });
});

describe("interrupted canvas runs", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it.each(["unavailable", "idle-pending", "alternating"] as const)(
    "requires a confirmed result and stops polling for %s", async scenario => {
      vi.useFakeTimers();
      let probes = 0;
      const draft = { revision: 1, document: { id: "canvas", title: "캔버스", blocks: [], conversation: [
        { id: "another-turn", question: "이전 질문", status: "complete" },
        ...(scenario === "idle-pending" ? [{ id: "submitted", question: "질문", status: "pending" }] : []),
      ] } };
      vi.stubGlobal("fetch", async (url: string) => {
        if (url.includes("/drafts/")) return Response.json(draft);
        probes++;
        if (scenario === "idle-pending") return Response.json({ status: "idle" });
        if (scenario === "alternating" && probes % 2 === 0) return Response.json({ status: "busy" });
        return Response.json({}, { status: 503 });
      });
      const outcome = expect(recoverCanvasRun("thread", "submitted", new AbortController().signal))
        .rejects.toThrow("캔버스를 다시 불러오세요.");
      await vi.advanceTimersByTimeAsync(120_000);
      await outcome;
      expect(probes).toBe(scenario === "alternating" ? 120 : 3);
      expect(vi.getTimerCount()).toBe(0);
    },
  );
});
