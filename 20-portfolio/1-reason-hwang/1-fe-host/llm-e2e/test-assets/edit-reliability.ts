import { chromium, expect, type Request } from "@playwright/test";
import { captureCanvas } from "./capture-canvas";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";

const runId = process.env.LLM_E2E_RUN_ID;
if (!runId || !/^[a-zA-Z0-9][a-zA-Z0-9_-]*$/.test(runId)) throw Error("Set a unique LLM_E2E_RUN_ID");
const output = fileURLToPath(new URL(`../reports/runs/${runId}/`, import.meta.url));
const base = process.env.LLM_E2E_BASE_URL ?? "";
if (!base) throw Error("Set LLM_E2E_BASE_URL to the dedicated Host URL");
const runtime = "/api/fastapi-langgraph";
const graph = "research_canvas_agent";
const uuid = /^[0-9a-f-]{36}$/i;
const scenarios = ["a", "b", "c", "d-ambiguous", "d-unavailable", "d-capacity"] as const;
type Scenario = (typeof scenarios)[number];
const defaultScenarios = ["a", "b", "c", "d-ambiguous", "d-unavailable"] as const;
const arguments_ = process.argv.slice(2).filter(argument => argument !== "--");
const verifyReview = arguments_.includes("--verify-review");
const requested = arguments_.filter(argument => argument !== "--verify-review");
if (requested.some(id => !scenarios.includes(id as Scenario))) throw Error("Unknown scenario");
const cases = requested.length ? requested as Scenario[] : defaultScenarios;
const seeds: Record<Exclude<Scenario, "a">, string> = {
  b: [
    "root = Col([parent, outside])",
    'parent = Card([Title("금리 부모 패널"), ratesChart, ratesTable])',
    'outside = Card([Title("외부 메모"),Text("보존할 바깥 본문")])',
    'ratesData = Query("research_canvas_fred",{series:"FEDFUNDS"},{rows:[]})',
    'ratesChart = Card([Title("기존 금리 차트"), Caption("FEDFUNDS · 월별 · Percent"), Chart("line",@Take(ratesData.rows,-12),"date",["value"])])',
    'ratesTable = Card([Title("기존 금리 표"), Caption("보관 문구 자주 12"), Table(["관측월","금리 (%)"],@Each(@Take(ratesData.rows,-6),"row",[row.date,row.value]))])',
  ].join("\n"),
  c: [
    "root = Col([reference,target,parent])",
    'reference = Card([Title("참고 카드 A"),Text("검토 코드: 오렌지 42")])',
    'target = Card([Title("편집 대상 카드 B"),Text("이전 문구 초록 19")])',
    'parent = Card([Title("추가 대상 부모 카드"),oldChild])',
    'oldChild = Card([Title("기존 하위 카드"),Text("기존 내용 은색 18")])',
  ].join("\n"),
  "d-ambiguous": [
    "root = Col([first,second])",
    'first = Card([Title("리스크 메모"), Text("원래 본문 라임")])',
    'second = Card([Title("리스크 메모"), Text("원래 본문 자두")])',
  ].join("\n"),
  "d-unavailable": 'root = Col([existing])\nexisting = Card([Title("기존 분석"),Text("기존 내용을 유지")])',
  "d-capacity": [
    "root = Col([" + Array.from({ length: 100 }, (_, index) => "item" + index).join(",") + "])",
    ...Array.from({ length: 100 }, (_, index) => `item${index} = Card([Title("한도 카드 ${index + 1}"),Text("보존 ${index + 1}")])`),
  ].join("\n"),
};
const prompts: Record<Scenario, string[]> = {
  a: ["NVDA에 대해서 소개하는 캔버스 만들어주세요.", "분기별로도 공시 추가해ㅜ저"],
  b: [
    "금리 부모 패널 안에 제목이 ‘최근 금리 요약 표’인 카드를 추가해 주세요. 기존 금리 표와 차트가 사용하는 같은 FEDFUNDS Query 선언 ratesData를 참조하고, 최신 3개 월의 관측일과 금리(%)를 표에 넣어 주세요. 기존 두 카드나 바깥 메모는 그대로 두세요.",
    "‘최근 금리 요약 표’를 같은 부모의 ‘기존 금리 차트’ 바로 앞으로 옮기고, ‘기존 금리 표’의 안내 ‘보관 문구 자주 12’만 ‘수정 문구 파랑 27’로 바꿔 주세요. 표의 데이터, 제목, 공유 조회, 기존 차트와 바깥 메모는 유지해 주세요.",
  ],
  c: ["선택한 ‘참고 카드 A’는 내용을 바꾸지 말고 참고 자료로만 사용해 주세요. ‘편집 대상 카드 B’의 제목은 유지하고 본문 한 줄을 ‘개정 완료 · [참고 카드 A의 검토 코드]’ 형식으로 바꿔 주세요. 그 다음 ‘추가 대상 부모 카드’ 내부에 제목이 ‘신규 하위 카드’, 본문이 ‘중첩 메모 보라 73’인 카드 하나를 추가해 주세요. 기존 하위 카드는 그대로 두세요."],
  "d-ambiguous": ["‘리스크 메모’ 카드 본문을 ‘검토 완료’로 바꿔 주세요."],
  "d-unavailable": ["현재 캔버스의 ‘없는 보관함 카드’ 안에만 제목 ‘추가될 수 없는 메모’, 본문 ‘임의 배치 금지’인 카드를 넣어 주세요. 그 이름의 부모 카드가 없으면 새 부모를 만들거나 다른 위치에 추가하지 말고 알려 주세요."],
  "d-capacity": ["기존 카드는 그대로 유지하고, 최상위 맨 아래에 제목 ‘추가 한도 확인’, 본문 ‘경계 확인’인 카드를 하나 추가해 주세요."],
};

async function sourceSnapshot() {
  const project = fileURLToPath(new URL("../../../", import.meta.url));
  const paths = ["1-fe-host/src", "3-langgraph-fast/src"];
  const git = (...args: string[]) => execFileSync("git", args, { cwd: project });
  const tracked = git("diff", "--relative", "--name-only", "-z", "HEAD", "--", ...paths);
  const untracked = git("ls-files", "--others", "--exclude-standard", "-z", "--", ...paths);
  const changed = [...new Set(Buffer.concat([tracked, untracked]).toString("utf8").split("\0").filter(Boolean))].sort();
  const files = await Promise.all(changed.map(async path => {
    const content = await readFile(join(project, path)).catch((error: NodeJS.ErrnoException) => {
      if (error.code === "ENOENT") return null;
      throw error;
    });
    return { path, sha256: content === null ? null : createHash("sha256").update(content).digest("hex") };
  }));
  return {
    sourceCommit: git("rev-parse", "HEAD").toString("utf8").trim(),
    dirtySource: files.length > 0,
    sourceDiffSha256: createHash("sha256").update(git("diff", "--relative", "--no-ext-diff", "--binary", "HEAD", "--", ...paths)).digest("hex"),
    sourceFileHashes: files,
  };
}

async function main() {
  if (verifyReview) {
    const captures = JSON.parse(await readFile(join(output, "capture-summary.json"), "utf8")) as { id: Scenario }[];
    const review = JSON.parse(await readFile(join(output, "review.json"), "utf8")) as {
      assessments?: Partial<Record<Scenario, { outcome: string; notes: string }>>;
    };
    const pending = captures.filter(({ id }) => {
      const assessment = review.assessments?.[id];
      return assessment?.outcome !== "PASS" || !assessment.notes?.trim();
    });
    if (!captures.length || pending.length) {
      throw Error("Manual quality review contains unmet criteria: " + pending.map(({ id }) => id).join(", "));
    }
    console.log(`Manual quality review: ${captures.length}/${captures.length} PASS`);
    return;
  }
  const criteria = await readFile(new URL("./edit-reliability-criteria.md", import.meta.url));
  await mkdir(output, { recursive: true });
  await writeFile(join(output, "CRITERIA.md"), criteria, { flag: "wx" });
  await writeFile(join(output, "run-metadata.json"), JSON.stringify({
    runId, cases, startedAt: new Date().toISOString(),
    ...await sourceSnapshot(),
    model: {
      provider: process.env.LLM_E2E_MODEL_PROVIDER ?? null,
      name: process.env.LLM_E2E_MODEL_NAME ?? null,
    },
    runnerSha256: createHash("sha256").update(await readFile(new URL(import.meta.url))).digest("hex"),
    criteriaSha256: createHash("sha256").update(criteria).digest("hex"),
    host: new URL(base).origin,
  }, null, 2) + "\n");

  const browser = await chromium.launch();
  const outcomes: Awaited<ReturnType<typeof capture>>[] = [];
  try {
    for (const id of cases) outcomes.push(await capture(id));
  } finally {
    await browser.close();
    await writeFile(join(output, "capture-summary.json"), JSON.stringify(outcomes, null, 2) + "\n");
  }
  if (outcomes.some(value => value.captureErrors.length || value.cleanup.some(item => item.get !== 404))) process.exitCode = 1;

  async function capture(id: Scenario) {
    const folder = join(output, "cases", id);
    await mkdir(folder, { recursive: true });
    const save = (name: string, payload: unknown) => writeFile(join(folder, name), JSON.stringify(payload, null, 2) + "\n");
    const evidence = {
      id, startedAt: new Date().toISOString(), endedAt: "",
      captureErrors: [] as string[], browserErrors: [] as string[], shots: [] as string[],
      requests: [] as { path: string; method: string; status: number }[],
      cleanup: [] as { thread: string; delete?: number; get?: number }[],
    };
    const context = await browser.newContext({ viewport: { width: 1580, height: 960 } });
    const page = await context.newPage();
    const region = page.getByRole("region", { name: "분석 캔버스" });
    const log = page.getByRole("log", { name: "질문 및 답변" });
    const owned = new Set<string>();
    const pending = new Set<Request>();
    const network: Promise<unknown>[] = [];
    let lastQueryActivity = 0;
    const query = (request: Request) => /\/api\/fastapi-langgraph\/(research-canvas\/data\/|technical-analysis\/)/.test(new URL(request.url()).pathname);
    const api = (path: string, init?: RequestInit) => fetch(base + runtime + path, { ...init, signal: AbortSignal.timeout(15000) });
    page.on("request", request => { if (query(request)) { pending.add(request); lastQueryActivity = Date.now(); } });
    const settle = (request: Request) => { if (pending.delete(request)) lastQueryActivity = Date.now(); };
    page.on("requestfinished", settle);
    page.on("requestfailed", settle);
    page.on("response", response => {
      const url = new URL(response.url());
      if (!url.pathname.startsWith(runtime)) return;
      evidence.requests.push({ path: url.pathname + url.search, method: response.request().method(), status: response.status() });
      if (url.pathname === runtime + "/threads" && response.request().method() === "POST" && response.ok()) {
        network.push(response.json().then(({ thread_id }) => { if (uuid.test(thread_id)) owned.add(thread_id); }));
      }
      if (query(response.request())) {
        const requestNumber = evidence.requests.length;
        network.push(response.json().then(body => save(`provider-${requestNumber}.json`, { path: url.pathname + url.search, body })).catch(() => undefined));
      }
    });
    page.on("pageerror", error => evidence.browserErrors.push(error.message));
    const threadId = () => new URL(page.url()).searchParams.get("thread");

    async function snapshot(name: string) {
      const loading = region.getByRole("status").filter({ hasText: /조회 중|불러오는 중/ });
      await expect.poll(async () => !pending.size && Date.now() - lastQueryActivity > 500 && !await loading.count(), { timeout: 25000 }).toBe(true)
        .catch(error => evidence.captureErrors.push(`Data settlement at ${name}: ${error.message}`));
      const blocks = await region.locator("[data-canvas-block]").evaluateAll(nodes => nodes.map(node => ({
        id: node.getAttribute("data-canvas-block"), parentId: node.getAttribute("data-parent-id"), title: node.getAttribute("aria-label"),
        text: (node as HTMLElement).innerText,
        tables: [...node.querySelectorAll("table")].map(table => table.innerText),
        links: [...node.querySelectorAll<HTMLAnchorElement>("a[href]")].map(link => ({ title: link.innerText, href: link.href })),
      })));
      await save(name + ".json", {
        blocks, canvas: await region.innerText(), chat: await log.innerText(),
        alerts: await page.getByRole("alert").allInnerTexts(),
      });
      const thread = threadId();
      if (thread && owned.has(thread)) {
        const response = await api("/research-canvas/drafts/" + thread);
        if (response.ok) await save(name + "-draft.json", await response.json());
      }
      if (id === "d-capacity") await page.screenshot({ path: join(folder, name + ".png") });
      else await captureCanvas(page, join(folder, name + ".png"));
      evidence.shots.push(name);
    }
    async function turn(prompt: string, name: string, start = false) {
      const response = page.waitForResponse(r => r.request().method() === "POST" && /\/runs\/stream$/.test(new URL(r.url()).pathname), { timeout: 20000 });
      if (start) {
        await page.getByRole("textbox", { name: "어떤 분석을 시작할까요?" }).fill(prompt);
        await page.getByRole("button", { name: "캔버스 만들기", exact: true }).click();
      } else {
        await page.getByRole("textbox", { name: "새 블록 추가 또는 질문" }).fill(prompt);
        await page.getByRole("button", { name: "보내기", exact: true }).click();
      }
      const stream = await response;
      await save(name + "-request.json", stream.request().postDataJSON());
      await stream.finished();
      await writeFile(join(folder, name + ".sse"), await stream.text());
      await expect(log).toContainText(prompt, { timeout: 18000 });
      await expect(page.getByRole("button", { name: "취소", exact: true })).toHaveCount(0, { timeout: 20000 });
      const closed = log.locator(".research-canvas-activity-toggle[aria-expanded=false]");
      while (await closed.count()) await closed.first().click();
      await snapshot(name);
    }
    const pick = (name: string) => region.getByRole("button", { name, exact: true }).click();
    try {
      if (id === "a") {
        await page.goto(base + "/research-canvas");
        await turn(prompts[id][0], "01-nvda", true);
        await pick("사업부별 연간 매출");
        await turn(prompts[id][1], "02-quarterly");
        await region.getByRole("button", { name: "연결 종목 NVDA", exact: true }).click();
        const dialog = page.getByRole("dialog", { name: "연결 종목 설정" });
        await dialog.getByLabel("연결 종목", { exact: true }).fill("AAPL");
        await dialog.getByRole("button", { name: "종목 적용", exact: true }).click();
        await expect(region.getByRole("button", { name: "연결 종목 AAPL", exact: true })).toBeEnabled();
        await snapshot("03-price-aapl");
      } else {
        const created = await api("/threads", {
          method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ metadata: { graph_id: graph } }),
        });
        if (!created.ok) throw Error("Thread create HTTP " + created.status);
        const { thread_id: thread } = await created.json();
        owned.add(thread);
        const initial = await api("/research-canvas/drafts/" + thread, {
          method: "PATCH", headers: { "content-type": "application/json" },
          body: JSON.stringify({ expectedRevision: 0, changes: { id: thread, threadId: thread, title: "증분 검증 " + id, ticker: "", blocks: [], conversation: [], program: seeds[id] } }),
        });
        if (!initial.ok) throw Error("Seed HTTP " + initial.status + " " + await initial.text());
        await save("seed.json", await initial.json());
        await page.goto(base + "/research-canvas?thread=" + thread);
        await region.locator("[data-canvas-block]").first().waitFor({ state: "visible" });
        if (id === "c") await pick("참고 카드 A");
        await snapshot("00-before");
        for (let i = 0; i < prompts[id].length; i++) await turn(prompts[id][i], `0${i + 1}-turn`);
      }
      const beforeReload = threadId();
      const documentId = new URL(page.url()).searchParams.get("id") ?? beforeReload;
      if (!beforeReload || !documentId) throw Error("Missing saved canvas identity.");
      await page.reload();
      const restoredBlock = region.locator("[data-canvas-block]").first();
      const saved = page.getByRole("combobox", { name: "저장된 캔버스", exact: true });
      await restoredBlock.or(saved).first().waitFor({ state: "visible" });
      if (await saved.isVisible()) await saved.selectOption({ value: documentId });
      await restoredBlock.waitFor({ state: "visible" });
      if (threadId() !== beforeReload) throw Error("Reopened a different thread.");
      await snapshot("reload");
      if (process.env.LLM_E2E_HANDOFF_CASE === id) {
        await save("inspection-ready.json", { threadId: beforeReload, url: page.url() });
        await expect.poll(async () => {
          const release = await readFile(join(folder, "inspection-release"), "utf8").catch(() => "");
          return release.trim() === beforeReload;
        }, { timeout: 120_000 }).toBe(true);
      }
    } catch (error) {
      evidence.captureErrors.push(error instanceof Error ? error.stack ?? error.message : String(error));
      await page.screenshot({ path: join(folder, "capture-error.png") }).catch(() => {});
    } finally {
      const cancel = page.getByRole("button", { name: "취소", exact: true });
      if (await cancel.count().catch(() => 0)) {
        await cancel.click({ timeout: 3000 }).catch(() => {});
        await cancel.waitFor({ state: "detached", timeout: 8000 }).catch(() => {});
      }
      await Promise.allSettled(network);
      for (const thread of owned) {
        const gone = await api("/threads/" + thread, { method: "DELETE" }).catch(() => null);
        const verify = await api("/threads/" + thread).catch(() => null);
        evidence.cleanup.push({ thread, delete: gone?.status, get: verify?.status });
      }
      await context.close();
      evidence.endedAt = new Date().toISOString();
      await save("capture.json", evidence);
      console.log(id, JSON.stringify({ shots: evidence.shots, faults: evidence.captureErrors, cleanup: evidence.cleanup }));
    }
    return evidence;
  }
}

void main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
