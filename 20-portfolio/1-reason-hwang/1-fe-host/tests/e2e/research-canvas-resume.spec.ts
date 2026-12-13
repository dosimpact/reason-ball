import { randomUUID } from "node:crypto";
import { once } from "node:events";
import { createServer, type ServerResponse } from "node:http";
import { expect, test, type Page } from "./fixtures/canvas-session";
import { mockCanvasDrafts, openSavedCanvas, type DraftRunInput } from "./fixtures/research-canvas-drafts";

const question = "거래량 변화를 정리해 줘";
const answer = "저장된 거래량 분석 결과입니다.";
const replay = "이전 거래량을 확인했습니다.";
const progress = "현재 거래량을 비교하고 있습니다.";
const threadId = randomUUID();
const runId = randomUUID();
const target = `/research-canvas?thread=${threadId}`;
const composer = (page: Page) => page.getByRole("textbox", { name: "새 블록 추가 또는 질문" });
const log = (page: Page) => page.getByRole("log", { name: "질문 및 답변" });

// Playwright route.fulfill buffers complete responses. Redirect only SSE calls to a
// per-test loopback listener so replay, live updates and disconnect are distinct.
async function withRun(page: Page, initiallyBusy: boolean, check: (run: {
  submissions: DraftRunInput[];
  joins: number[];
  cancellations: string[];
  publish: (message: string) => void;
  finish: (publishResult?: boolean) => void;
  disconnect: () => void;
}) => Promise<void>) {
  const drafts = await mockCanvasDrafts(page, { initial: {
    id: "resume", title: "거래량 분석", threadId, blocks: [], conversation: [],
  } });
  drafts.seed({ id: "other", title: "독립 분석", blocks: [], conversation: [] });
  const submissions: DraftRunInput[] = [];
  const joins: number[] = [];
  const cancellations: string[] = [];
  let busy = initiallyBusy;
  const run = () => ({
    run_id: runId, thread_id: threadId, assistant_id: "research_canvas_agent",
    status: busy ? "running" : "success",
    kwargs: { input: submissions[0] ?? { question, expectedRevision: 1, turnId: "ongoing" } },
  });
  const responses = new Set<ServerResponse>();
  const events: string[] = [];
  function send(event: string, data: unknown) {
    const chunk = `id: ${events.length + 1}\nevent: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
    events.push(chunk);
    for (const response of responses) response.write(chunk);
  }
  const publish = (message: string) => send("custom", { type: "status", message });
  const disconnect = () => {
    for (const response of responses) response.end();
    responses.clear();
  };
  const server = createServer((req, res) => {
    res.setHeader("Access-Control-Allow-Origin", req.headers.origin ?? "*");
    res.setHeader("Access-Control-Allow-Credentials", "true");
    res.setHeader("Access-Control-Allow-Headers", req.headers["access-control-request-headers"] ?? "*");
    if (req.method === "OPTIONS") return res.end();
    req.resume();
    res.writeHead(200, { "Content-Type": "text/event-stream", "Cache-Control": "no-store" });
    const cursor = Number(req.headers["last-event-id"] ?? 0);
    res.write(events.slice(cursor).join(""));
    if (!busy) return res.end();
    responses.add(res);
    res.once("close", () => responses.delete(res));
  });
  server.listen(0, "127.0.0.1");
  try {
    await once(server, "listening");
    const address = server.address();
    if (!address || typeof address === "string") throw new Error("Missing SSE listener");
    const location = `http://127.0.0.1:${address.port}/stream`;
    const prefix = `**/api/fastapi-langgraph/threads/${threadId}`;
    send("metadata", { run_id: runId });
    publish(replay);
    await page.route(prefix, route => route.fulfill({ json: { status: busy ? "busy" : "idle" } }));
    await page.route(prefix + "/runs?*", route => route.fulfill({ json: [run()] }));
    await page.route(prefix + "/runs/stream", route => {
      submissions.push(route.request().postDataJSON().input);
      busy = true;
      return route.fulfill({ status: 307, headers: { location } });
    });
    await page.route(prefix + `/runs/${runId}/stream*`, route => {
      joins.push(Number(route.request().headers()["last-event-id"] ?? 0));
      return route.fulfill({ status: 307, headers: { location } });
    });
    await page.route(prefix + `/runs/${runId}/cancel*`, route => {
      cancellations.push(route.request().method());
      busy = false;
      send("end", {});
      disconnect();
      return route.fulfill({ json: { ...run(), status: "interrupted" } });
    });
    await check({
      submissions, joins, cancellations, publish, disconnect,
      finish(publishResult = true) {
        drafts.commit(threadId, run().kwargs.input, answer);
        busy = false;
        if (publishResult) send("custom", { type: "done", answer });
        send("end", {});
        disconnect();
      },
    });
  } finally {
    disconnect();
    server.closeAllConnections();
    server.close();
    await once(server, "close");
  }
}

test("return and reload join a single running turn, replay progress and load the committed answer", async ({ page }) => {
  await withRun(page, false, async run => {
    await page.goto(target);
    await composer(page).fill(question);
    await page.getByRole("button", { name: "보내기", exact: true }).click();
    await expect(log(page).getByText(replay)).toBeVisible();
    await page.getByRole("button", { name: "저장된 캔버스" }).click();
    await page.getByRole("menuitem", { name: "새 캔버스" }).click();
    await openSavedCanvas(page, "resume");
    await expect(log(page).getByText(replay)).toBeVisible();
    await expect(composer(page)).toBeDisabled();
    run.publish(progress);
    await expect(log(page).getByText(progress)).toBeVisible();
    await page.reload();
    await expect(log(page).getByText(progress)).toBeVisible();
    await expect(log(page).getByText(replay)).toHaveCount(1);
    await expect(log(page).getByText(question)).toHaveCount(1);
    run.finish();
    await expect(log(page).getByText(answer)).toBeVisible();
    await expect(log(page).getByText(question)).toHaveCount(1);
    await expect(composer(page)).toBeEnabled();
    expect(run.joins.length).toBeGreaterThanOrEqual(2);
    expect(run.submissions).toHaveLength(1);
    expect(run.cancellations).toHaveLength(0);
  });
});

test("leaving a joined run does not cancel it or leak activity, returning allows explicit cancellation", async ({ page }) => {
  await withRun(page, true, async run => {
    await page.goto(target);
    await expect(log(page).getByText(replay)).toBeVisible();
    const picker = page.getByRole("button", { name: "저장된 캔버스", exact: true });
    await picker.click();
    await page.getByRole("menuitemradio", { name: "독립 분석" }).click();
    await expect(composer(page)).toBeEnabled();
    run.publish(progress);
    await expect(log(page).getByText(progress)).toHaveCount(0);
    expect(run.cancellations).toHaveLength(0);
    await picker.click();
    await page.getByRole("menuitemradio", { name: "거래량 분석" }).click();
    await expect(log(page).getByText(progress)).toBeVisible();
    await page.getByRole("button", { name: "취소", exact: true }).click();
    await expect(composer(page)).toBeEnabled();
    await expect(log(page).getByText("실행을 취소했습니다.")).toBeVisible();
    expect(run.cancellations).toEqual(["POST"]);
    expect(run.submissions).toHaveLength(0);
  });
});

test("a dropped join recovers a completed draft without submitting another run", async ({ page }) => {
  await withRun(page, true, async run => {
    await page.goto(target);
    await expect(log(page).getByText(replay)).toBeVisible();
    run.disconnect();
    await expect.poll(() => run.joins).toEqual([0, 2]);
    run.publish(progress);
    await expect(log(page).getByText(progress)).toBeVisible();
    await expect(log(page).getByText(replay)).toHaveCount(1);
    // A terminal frame can arrive without a final custom event.
    run.finish(false);
    await expect(log(page).getByText(answer)).toBeVisible();
    await expect(composer(page)).toBeEnabled();
    expect(run.submissions).toHaveLength(0);
  });
});
