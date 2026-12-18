import { test as base, expect, type BrowserContext, type Page, type Request } from "@playwright/test";
import { writeFile } from "node:fs/promises";
import { captureCanvas } from "./capture-canvas";

type WorkerFixtures = {
  workerGuestState: Awaited<ReturnType<BrowserContext["storageState"]>>;
};

const test = base.extend<{}, WorkerFixtures>({
  workerGuestState: [async ({ browser }, use, workerInfo) => {
    const context = await browser.newContext({ baseURL: workerInfo.project.use.baseURL });
    try {
      const result = await context.request.post("/api/auth/guest", { maxRedirects: 0 });
      expect(result.headers().location).toBe("/research-canvas");
      await use(await context.storageState());
    } finally {
      await context.close();
    }
  }, { scope: "worker" }],
  storageState: async ({ workerGuestState }, use) => {
    await use(workerGuestState);
  },
});


const runtime = "/api/fastapi-langgraph";
const uuid = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const generationTimeout = 240_000;
const canvasQueryPath = /^\/api\/fastapi-langgraph\/(research-canvas\/data\/|technical-analysis\/)/;

test.setTimeout(generationTimeout + 90_000);

type Scenario = { id: string; groupId: string; prompt: string; starterGroup?: string; criteria: readonly string[] };
export function registerCanvasCases(cases: readonly Scenario[], commonCriteria: readonly string[], collectCitations = false) {
  for (const scenario of cases) {
    test(`${scenario.id} ${scenario.prompt}`, async ({ page }, info) => {
      const request = page.request;
      const ownedThreads = new Set<string>();
      const requests: { method: string; path: string; status: number }[] = [];
      const threadResponses: Promise<void>[] = [];
      const pendingQueries = new Set<Request>();
      let lastQueryActivity = Date.now();
      page.on("request", request => {
        if (!canvasQueryPath.test(new URL(request.url()).pathname)) return;
        pendingQueries.add(request);
        lastQueryActivity = Date.now();
      });
      const settleQuery = (request: Request) => {
        if (pendingQueries.delete(request)) lastQueryActivity = Date.now();
      };
      page.on("requestfinished", settleQuery);
      page.on("requestfailed", settleQuery);
      page.on("response", response => {
        const path = new URL(response.url()).pathname;
        if (!path.startsWith(runtime + "/")) return;
        const method = response.request().method();
        requests.push({ method, path, status: response.status() });
        if (path === runtime + "/threads" && method === "POST" && response.ok()) {
          threadResponses.push(response.json().then(({ thread_id }) => {
            if (typeof thread_id === "string" && uuid.test(thread_id)) ownedThreads.add(thread_id);
          }));
        }
      });

      const started = Date.now();
      let captureFailure: unknown;
      try {
        await page.goto("/research-canvas");
        if (scenario.starterGroup) {
          await page.locator("summary").filter({ hasText: scenario.starterGroup }).click();
          await page.getByRole("button", { name: scenario.prompt, exact: true }).click();
        } else {
          await page.getByRole("textbox", { name: "어떤 분석을 시작할까요?" }).fill(scenario.prompt);
          await page.getByRole("button", { name: "캔버스 만들기", exact: true }).click();
        }

        // Cancel disappears only after the committed turn is reloaded or the run fails.
        const main = page.locator(".research-canvas-shell");
        const chat = main.getByRole("log", { name: "질문 및 답변" });
        const startupError = main.locator(":scope > [role=alert]");
        await expect(chat.getByText(scenario.prompt).or(startupError)).toBeVisible({ timeout: 30_000 });
        await expect(main.getByRole("button", { name: "취소", exact: true })).toHaveCount(0, { timeout: generationTimeout });
        if (collectCitations && await chat.getByText("실행 결과를 받지 못했습니다.").count()) {
          await Promise.all(threadResponses);
          const id = [...ownedThreads][0];
          if (id) {
            await expect.poll(async () => {
              const list = await request.get(`${runtime}/threads/${id}/runs`);
              if (!list.ok()) return false;
              const runs: { status: string }[] = await list.json();
              return runs.length > 0 && runs.every(run =>
                ["success", "error", "interrupted", "timeout", "cancelled"].includes(run.status));
            }, { timeout: generationTimeout }).toBe(true);
            await page.reload();
            await expect(chat.getByText(scenario.prompt)).toBeVisible({ timeout: 15000 });
          }
        }
        // A streaming response can race the first render. Never capture an empty draft as a completed case.
        await expect(chat.getByText(scenario.prompt)).toBeVisible({ timeout: 15_000 });
        await expect(chat.locator(".research-canvas-chat-answer, .research-canvas-inline-answer").first())
          .toBeVisible({ timeout: 15_000 });
        const canvas = main.getByRole("region", { name: "분석 캔버스" });
        const loading = canvas.getByRole("status").filter({ hasText: /조회 중|불러오는 중/ });
        lastQueryActivity = Date.now();
        await expect.poll(async () => !pendingQueries.size && Date.now() - lastQueryActivity >= 500 && !await loading.count(), {
          timeout: 45_000, message: "캔버스의 화면 데이터 조회가 끝났는지 확인",
        }).toBe(true);
      } catch (error) {
        captureFailure = error;
      }

      try {
        const main = page.locator(".research-canvas-shell");
        const log = main.getByRole("log", { name: "질문 및 답변" });
        const activity = log.locator(".research-canvas-activity-toggle[aria-expanded=false]");
        if (await activity.count()) await activity.first().click({ timeout: 5000 });
        const canvas = main.getByRole("region", { name: "분석 캔버스" });
        const blocks = await canvas.locator("[data-canvas-block]").evaluateAll(nodes => nodes.map(node => {
          const element = node as HTMLElement;
          return {
            id: element.dataset.canvasBlock,
            parentId: element.dataset.parentId,
            label: element.getAttribute("aria-label"),
            text: element.innerText,
            tables: [...element.querySelectorAll("table")].map(table => ({
              rows: table.rows.length,
              text: table.innerText,
            })),
            links: [...element.querySelectorAll("a[href]")].map(link => ({
              label: link.textContent?.trim(),
              href: (link as HTMLAnchorElement).href,
            })),
          };
        }));
        const readText = async (region: ReturnType<Page["locator"]>) =>
          await region.count() ? region.innerText({ timeout: 5000 }) : "";
        const observedTools = log.locator('ol[aria-label="도구 호출 목록"] > li');
        const evidence = {
          renderedRows: await canvas.locator("table").evaluateAll(tables =>
            tables.map(table => table.querySelectorAll("tbody tr").length)),
          lineCharts: await canvas.locator('svg[aria-label^="line chart"] path').count(),
          toolCalls: (await observedTools.count()) || undefined,
          answer: await readText(log.locator(".research-canvas-chat-answer, .research-canvas-inline-answer").last()),
          id: scenario.id,
          groupId: scenario.groupId,
          input: scenario.prompt,
          startedAt: new Date(started).toISOString(),
          ownedThreadIds: [...ownedThreads],
          elapsedMs: Date.now() - started,
          capturedAt: new Date().toISOString(),
          runnerError: captureFailure instanceof Error ? captureFailure.message : undefined,
          blocks,
          canvas: await readText(canvas),
          chat: await readText(log),
          alerts: await main.getByRole("alert").allInnerTexts(),
          requests,
        };
        await writeFile(info.outputPath("evidence.json"), JSON.stringify(evidence, null, 2));
        await info.attach("내용 및 판정 기준", {
          body: JSON.stringify({ ...evidence, commonCriteria, criteria: scenario.criteria }, null, 2),
          contentType: "application/json",
        });

        await Promise.all(threadResponses);
        const threadId = new URL(page.url()).searchParams.get("thread");
        if (threadId && ownedThreads.has(threadId)) {
          const draft = await request.get(`${runtime}/research-canvas/drafts/${threadId}`, { timeout: 8000 });
          if (draft.ok()) await writeFile(info.outputPath("draft.json"), await draft.text());
        }

        const screenshot = info.outputPath("canvas.png");
        await captureCanvas(page, screenshot);
        await info.attach("캔버스 및 대화", { path: screenshot, contentType: "image/png" });
        if (collectCitations) {
          const citations = main.locator('a[href*="/sec-pilot-evidence?"]');
          const urls = [...new Set(await citations.evaluateAll(links => links.map(node => (node as HTMLAnchorElement).href)))];
          const opened = [];
          for (const [index, url] of urls.entries()) {
            const anchor = citations.filter({ visible: true });
            let found = false;
            for (const link of await anchor.all()) {
              if (await link.evaluate(node => (node as HTMLAnchorElement).href) !== url) continue;
              const popup = page.context().waitForEvent("page");
              await link.click({ button: "middle" });
              const view = await popup;
              try {
                await view.waitForURL(url);
                await view.waitForLoadState("domcontentloaded");
                const status = await view.evaluate(() => (performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming)?.responseStatus);
                const body = await view.locator("body").innerText();
                const filename = `citation-${index + 1}.png`;
                await view.screenshot({ path: info.outputPath(filename) });
                opened.push({ url, status, text: body, filename });
                found = true;
              } finally {
                await view.close();
              }
              break;
            }
            if (!found) opened.push({ url, status: 0, text: "링크가 화면에 표시되지 않음" });
          }
          await writeFile(info.outputPath("citations.json"), JSON.stringify(opened, null, 2));
          if (scenario.starterGroup) {
            expect(evidence.alerts).toEqual([]);
            expect(blocks.length).toBeGreaterThan(0);
            expect(opened.some(item => item.status === 200 && /Item /.test(item.text))).toBe(true);
          }
        }
      } finally {
        await cleanupOwnedThreads(page, request, threadResponses, ownedThreads);
      }
      if (captureFailure) throw captureFailure;
    });
  }

}

async function cleanupOwnedThreads(
  page: Page,
  request: Page["request"],
  threadResponses: Promise<void>[],
  ownedThreads: Set<string>,
) {
  const cancel = page.locator(".research-canvas-shell").getByRole("button", { name: "취소", exact: true });
  if (await cancel.count() && await cancel.isEnabled()) {
    await cancel.click({ timeout: 5000 }).catch(() => {});
    await cancel.waitFor({ state: "detached", timeout: 8000 }).catch(() => {});
  }
  await Promise.all(threadResponses);
  for (const threadId of ownedThreads) {
    await expect.poll(async () => {
      const response = await request.delete(`${runtime}/threads/${threadId}`, { timeout: 8000 });
      return [200, 204, 404].includes(response.status());
    }, { timeout: 120000, intervals: [500, 1500, 3000] }).toBe(true);
    expect((await request.get(`${runtime}/threads/${threadId}`)).status()).toBe(404);
  }
}
