import { chromium } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import { resolve, join } from "node:path";

import { researchCanvasStarterGroups, secPilotStarterQuestions } from "../src/_pages/research-canvas/model/starter-groups.ts";

const output = resolve(process.argv[2]);
const filter = process.argv.slice(3);
const url = process.env.CANVAS_URL || "http://localhost:2983/research-canvas";
const server = process.env.GRAPH_URL || "http://localhost:2981";
await mkdir(output, { recursive: true });
const browser = await chromium.launch({ channel: "chrome" });
const failures = [];
try {
  const home = await browser.newPage();
  await home.goto(url, { waitUntil: "domcontentloaded", timeout: 120000 });
  const starterButtons = ".research-canvas-representative-questions button, .research-canvas-starter-groups button";
  const topicButtons = ".research-canvas-workbooks button";
  await home.locator(starterButtons).first().waitFor();
  const titles = await home.locator(starterButtons).locator("span:first-child").allTextContents();
  const cases = [];
  for (const [g, group] of researchCanvasStarterGroups.entries()) {
    for (const [i, title] of group.questions.entries()) {
      if (!titles.includes(title)) {
        if (secPilotStarterQuestions.includes(title)) continue;
        throw Error(`화면에서 시작 질문을 찾지 못했습니다: ${title}`);
      }
      cases.push({ id: `starter-${g + 1}-${i + 1}`, label: group.label, title, groupId: group.id, g, i });
    }
  }
  if (!titles.length || cases.length !== titles.length) throw Error("시작 질문 목록과 화면의 질문이 일치하지 않습니다.");
  const topics = await home.locator(topicButtons).locator("strong").allTextContents();
  if (!topics.length) throw Error("주제별 캔버스가 없습니다.");
  for (const [i, title] of topics.entries()) cases.push({ id: `topic-${i + 1}`, label: "주제별 캔버스", title, i });
  await home.close();
  const queue = cases.filter(c => !filter.length || filter.includes(c.id));
  if (filter.some(id => !queue.some(item => item.id === id))) throw Error("등록되지 않은 버튼 ID가 포함됐습니다.");
  async function worker() {
    while (queue.length) {
      const item = queue.shift();
      const context = await browser.newContext({ viewport: { width: 1500, height: 1000 } });
      const result = { ...item, done: false };
      const threads = new Set();
      const threadCreations = [];
      let page;
      try {
        page = await context.newPage();
        const queries = [];
        const pendingQueries = new Map();
        const dataPath = /\/api\/fastapi-langgraph\/(?:research-canvas\/data\/|technical-analysis\/)/;
        page.on("request", request => {
          if (!dataPath.test(request.url())) return;
          const url = new URL(request.url());
          const query = { path: url.pathname + url.search };
          queries.push(query);
          pendingQueries.set(request, query);
        });
        page.on("requestfinished", async request => {
          const query = pendingQueries.get(request);
          if (!query) return;
          try {
            const response = await request.response();
            query.status = response.status();
            if (response.headers()["content-type"]?.includes("json")) {
              const data = await response.json();
              if (Array.isArray(data?.rows)) query.rows = data.rows.length;
              if (Array.isArray(data?.bars)) query.bars = data.bars.length;
              if (data?.error || data?.status === "error") query.error = String(data.error || data.status).slice(0, 300);
            }
          } catch (error) {
            query.error = String(error).slice(0, 300);
          } finally {
            pendingQueries.delete(request);
          }
        });
        page.on("requestfailed", request => {
          const query = pendingQueries.get(request);
          if (!query) return;
          query.failure = request.failure()?.errorText;
          pendingQueries.delete(request);
        });
        result.queries = queries;
        page.on("request", request => {
          const thread = new URL(request.url()).pathname.match(/\/threads\/([a-f0-9-]+)\/runs\/stream$/)?.[1];
          if (thread) threads.add(thread);
        });
        page.on("requestfinished", request => {
          if (request.method() !== "POST" || !new URL(request.url()).pathname.endsWith("/api/fastapi-langgraph/threads")) return;
          threadCreations.push((async () => {
            const response = await request.response();
            if (!response?.ok()) return;
            const { thread_id: thread } = await response.json();
            if (typeof thread === "string" && /^[a-f0-9-]+$/.test(thread)) threads.add(thread);
          })().catch(() => {}));
        });
        await page.goto(url, { waitUntil: "domcontentloaded", timeout: 120000 });
        const button = page.locator(item.groupId ? starterButtons : topicButtons).filter({
          has: page.getByText(item.title, { exact: true }),
        });
        const closed = button.locator("xpath=ancestor::details[not(@open)]/summary");
        while (await closed.count()) await closed.first().click();
        await button.click();
        const question = await page.locator("#research-canvas-question").inputValue();
        if (!question.trim()) throw Error("예제 선택 후 입력창이 비어 있습니다.");
        const [response] = await Promise.all([
          page.waitForResponse(r => r.request().method() === "POST" && r.url().endsWith("/runs/stream"), { timeout: 150000 }),
          page.getByRole("button", { name: "캔버스 만들기", exact: true }).click(),
        ]);
        const input = response.request().postDataJSON().input;
        result.question = input.question;
        if (result.question !== question) throw Error("선택한 질문과 전송된 질문이 다릅니다.");
        result.workbook = input.workbook ?? null;
        const events = (await response.text()).split("\n").filter(l => l.startsWith("data: ")).map(l => JSON.parse(l.slice(6)));
        result.activity = events.filter(e => e.type === "status").map(e => e.message);
        const patches = events.filter(e => e.type === "patch").map(e => e.program);
        result.components = [...new Set(patches.flatMap(p => Array.from(p.matchAll(/\b([A-Z][A-Za-z0-9]*)\(/g), m => m[1])))];
        result.done = events.some(e => e.type === "done");
        result.errors = events.filter(e => e.type === "error").map(e => e.message);
        if (!result.done || !patches.length || result.workbook || result.errors.length) {
          throw Error("일반 조사 경로의 캔버스 생성 미완료 또는 스트림 오류");
        }
        const blocks = page.locator("[data-canvas-block]");
        await blocks.first().waitFor();
        const loading = blocks.locator('[aria-busy="true"]:visible');
        const alerts = blocks.getByRole("alert");
        let settledSince;
        const deadline = Date.now() + 45000;
        while (Date.now() < deadline) {
          const busy = pendingQueries.size || await loading.count();
          settledSince = busy ? undefined : settledSince ?? Date.now();
          if (settledSince && Date.now() - settledSince >= 500) break;
          await new Promise(resolve => setTimeout(resolve, 100));
        }
        result.pendingData = Boolean(pendingQueries.size || await loading.count());
        result.blocks = await blocks.count();
        result.alerts = [...new Set([
          ...await alerts.allInnerTexts(),
          ...await blocks.getByText(/조회 응답이 .*안에 완료되지 않았습니다|조회에 실패했습니다/).allInnerTexts(),
        ])];
        result.tableRows = await blocks.locator("tbody tr").count();
        result.chartCanvases = await blocks.locator("canvas").count();
        const panels = blocks.getByRole("region", { name: "데이터 조회" });
        const firstTable = blocks.locator("table:visible").first();
        if (result.tableRows && ["starter-1-2", "starter-1-4"].includes(item.id)) {
          result.secHeaders = await firstTable.locator("thead th").allInnerTexts();
          result.secRows = await firstTable.locator("tbody tr").evaluateAll(rows => rows.map(row => ({
            cells: Array.from(row.cells, cell => cell.innerText),
            links: Array.from(row.querySelectorAll("a[href]"), link => link.href),
          })));
        }
        const evidence = await panels.count() ? panels.first() : blocks.nth(Math.min(1, result.blocks - 1));
        await evidence.scrollIntoViewIfNeeded();
        await page.mouse.move(4, 4);
        result.visibleText = (await blocks.allInnerTexts()).join("\n").slice(0, 8000);
        await page.screenshot({ path: join(output, item.id + ".png") });
        if (result.pendingData) throw Error("화면 데이터 조회 시간이 초과됐습니다.");
        const queryErrors = queries.filter(query => query.status >= 400 || query.error || (query.failure && !queries.some(
          retry => retry.path === query.path && retry.status >= 200 && retry.status < 300 && !retry.error
        )));
        if (result.alerts.length || queryErrors.length) throw Error("화면 또는 데이터 요청에서 조회 오류가 발생했습니다.");
        if (item.g === 0 && [1, 3].includes(item.i) && !result.secRows?.length) throw Error("SEC 실적 표에 데이터 행이 없습니다.");
        const revenueColumn = result.secHeaders?.findIndex(header => /매출|revenue|sales/i.test(header)) ?? -1;
        if (item.id === "starter-1-2" && result.secRows.some(row => revenueColumn >= 0
          ? !/[0-9]/.test(row.cells[revenueColumn] ?? "")
          : !/매출|revenue|sales/i.test(row.cells.slice(1).join(" ")))) {
          throw Error("분기 매출 표에 매출 외 지표가 포함됐습니다.");
        }
        if (item.id === "starter-1-4") {
          const netIncome = result.secRows.filter(row => /순이익|NetIncomeLoss|ProfitLoss/i.test(row.cells.slice(1).join(" ")));
          const quarters = new Set(netIncome.map(row => row.cells[0].match(/\d{4}-\d{2}-\d{2}/g)?.at(-1)).filter(Boolean));
          if (quarters.size !== 4 || netIncome.some(row => !row.links.some(link => /https?:\/\/(?:www\.)?sec\.gov\//i.test(link)))) {
            throw Error("SEC 원문 링크가 있는 순이익 공시 분기 4개를 확인하지 못했습니다.");
          }
        }
        if (item.groupId === "price-and-volume" && !result.chartCanvases) throw Error("가격 차트가 렌더링되지 않았습니다.");
      } catch (err) {
        failures.push(item.id);
        result.failure = String(err).slice(0, 400);
        if (page && !result.visibleText) {
          await page.screenshot({ path: join(output, item.id + ".png"), timeout: 5000 }).catch(() => {});
        }
      } finally {
        await Promise.all(threadCreations);
        await context.close();
        for (const thread of threads) {
          try {
            const response = await fetch(server + "/threads/" + thread, { method: "DELETE", signal: AbortSignal.timeout(5000) });
            if (!response.ok) result.cleanupError = `HTTP ${response.status}`;
          } catch (error) {
            result.cleanupError = String(error).slice(0, 300);
          }
        }
        await writeFile(join(output, item.id + ".json"), JSON.stringify(result, null, 2) + "\n");
        console.log(item.id, result.blocks ?? 0, result.failure ?? "ok");
      }
    }
  }
  await Promise.all(Array.from({ length: Number(process.env.CANVAS_WORKERS || 4) }, worker));
} finally {
  await browser.close();
}
if (failures.length) process.exitCode = 1;
