import { Client } from "@langchain/langgraph-sdk";
import { afterEach, describe, expect, it, vi } from "vitest";
import { getActiveCanvasRun, joinResearchCanvas, runResearchCanvas } from "./research-canvas";

const turn = { question: "시세를 조회해줘", turnId: "turn", expectedRevision: 2 };
const metadata = 'id: 1\nevent: metadata\ndata: {"run_id":"running"}\n\n';
const activity = 'id: 2\nevent: custom\ndata: {"type":"status","message":"조회 중"}\n\n';
const done = 'id: 3\nevent: custom\ndata: {"type":"done","answer":"완료"}\n\n';
const end = 'id: 4\nevent: end\ndata: {}\n\n';

function observer(...frames: string[]) {
  const requests: Request[] = [];
  const client = new Client({
    apiUrl: "http://localhost/api/fastapi-langgraph",
    callerOptions: {
      maxRetries: 0,
      fetch: async (url: RequestInfo | URL, init?: RequestInit) => {
        requests.push(new Request(url, init));
        return new Response(frames.shift(), { headers: { "Content-Type": "text/event-stream" } });
      },
    },
  });
  return {
    requests, client, threadId: "thread", signal: new AbortController().signal,
    onRun: vi.fn(), onPatch: vi.fn(), onActivity: vi.fn(), onReplayStart: vi.fn(),
  };
}

describe("canvas stream replay", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("prefers the executing turn over pending, stale and malformed runs", async () => {
    const kwargs = { input: turn };
    vi.stubGlobal("fetch", async () => Response.json([
      { run_id: "queued", status: "pending", kwargs },
      { run_id: "complete", status: "success", kwargs },
      { run_id: "empty", status: "running", kwargs: {} },
      { run_id: "running", status: "running", kwargs },
    ]));
    expect(await getActiveCanvasRun("thread")).toEqual({ runId: "running", ...turn });
  });

  it("submits once and resumes through the SDK with the last consumed cursor", async () => {
    const target = observer(metadata + activity, activity + done + end);
    expect((await runResearchCanvas({ ...turn, ...target })).answer).toBe("완료");
    expect(target.requests.map(req => req.method)).toEqual(["POST", "GET"]);
    expect(target.requests[1].url).toContain("/threads/thread/runs/running/stream");
    expect(target.requests[1].headers.get("last-event-id")).toBe("2");
    expect(target.onRun).toHaveBeenCalledExactlyOnceWith("running");
    expect(target.onActivity).toHaveBeenCalledTimes(1);
    expect(target.onReplayStart).not.toHaveBeenCalled();
  });

  it("joins without posting and resets previews before replaying unnumbered updates", async () => {
    const target = observer(activity.replace("id: 2\n", ""), metadata + activity + done + end);
    expect((await joinResearchCanvas({ ...target, runId: "running" })).answer).toBe("완료");
    expect(target.requests.map(req => req.method)).toEqual(["GET", "GET"]);
    expect(target.onReplayStart).toHaveBeenCalledTimes(1);
  });

  it.each([metadata + done, metadata + 'event: error\ndata: {"error":"stream_buffer_gap"}\n\n'])(
    "leaves recovery to the authoritative draft if replay has a gap", async frames => {
      const target = observer(frames);
      await expect(joinResearchCanvas({ ...target, runId: "running" })).rejects.toThrow("실행 기록");
      expect(target.requests).toHaveLength(1);
    },
  );

  it("does not reconnect after navigation", async () => {
    const target = observer(metadata + activity);
    const controller = new AbortController();
    target.onActivity.mockImplementation(() => controller.abort());
    await expect(joinResearchCanvas({ ...target, signal: controller.signal, runId: "running" }))
      .rejects.toMatchObject({ name: "AbortError" });
    expect(target.requests).toHaveLength(1);
  });
});
