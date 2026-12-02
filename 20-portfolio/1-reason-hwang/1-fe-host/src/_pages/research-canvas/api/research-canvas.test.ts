import type { Client } from "@langchain/langgraph-sdk";
import { describe, expect, it, vi } from "vitest";
import { researchCanvasDocument } from "../model/research-canvas";
import { recordCanvasActivity, type CanvasActivity } from "../model/run-activity";
import { runResearchCanvas } from "./research-canvas";

vi.mock("@/shared/ui/intelligent-ui", () => ({}));
vi.mock("@/shared/config", () => ({
  OpenuiSystemPromptSpec: { schema: { $defs: { Chart: { properties: {} } } } },
}));

describe("research canvas run activity", () => {
  it("streams todo snapshots and tool updates into a restorable activity history", async () => {
    const first = { type: "todos", todos: [{ content: "Review filings", status: "pending" }] } as const;
    const last = { type: "todos", todos: [{ content: "Review filings", status: "completed" }] } as const;
    const started = { id: "filings-1", name: "SEC 공시 조회", status: "running" };
    const finished = { ...started, status: "success" };
    const status = { type: "status", message: "자료를 찾고 있습니다." };
    const summaries = ["공시를 확인합니다.", "공시를 확인합니다. 비교 기간을 검토합니다."];
    const messages = [status, first, { type: "reasoning_summary", summary: summaries[0] },
      { ...status, activity: started }, last, { type: "reasoning_summary", summary: summaries[1] },
      { ...status, activity: finished }, { type: "done", answer: "확인했습니다." }];
    const stream = vi.fn(async function* () {
      for (const data of messages) yield { event: "custom", data };
    });
    const client = { runs: { stream } } as unknown as Client;
    let activities: CanvasActivity[] = [];
    const onReasoningSummary = vi.fn();

    const result = await runResearchCanvas({
      client, threadId: "thread-1", question: "공시를 검토해 주세요.", expectedRevision: 1, turnId: "turn-1",
      signal: new AbortController().signal, onRun: vi.fn(), onPatch: vi.fn(),
      onActivity: event => { activities = recordCanvasActivity(activities, event); },
      onReasoningSummary,
    });

    expect(result.answer).toBe("확인했습니다.");
    expect(onReasoningSummary.mock.calls).toEqual(summaries.map(summary => [summary]));
    expect(activities).toEqual([status, last, { type: "tool", ...finished }]);
    const turn = researchCanvasDocument.shape.conversation.element.parse({
      id: "turn-1", question: "공시를 검토해 주세요.", status: "complete", activities, reasoningSummary: summaries[1],
    });
    expect(turn.activities).toEqual(activities);
    expect(turn.reasoningSummary).toBe(summaries[1]);
  });
});
