import { expect, test, type Page } from "@playwright/test";
import { reloadAndOpenSavedCanvas, mockCanvasDrafts, type DraftRunInput } from "./fixtures/research-canvas-drafts";
import { canvasStatements, indexCanvasProgram } from "../../src/_pages/research-canvas/model/canvas-program";
import type { CanvasPatch } from "../../src/_pages/research-canvas/api/research-canvas";
import type { Query, ResearchCanvas } from "../../src/_pages/research-canvas/model/research-canvas";

const threadId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const question = "AAPL 분기 매출을 비교해 줘";
const reasoningSummary = "비교할 분기와 공시 출처를 확인했습니다.";
const followUpSummary = "공시의 매출 지표를 비교했습니다.";
const previousQuestion = "NVDA 최근 3개월 주가와 RSI를 보여줘";
const previousAnswer = "NVDA의 최근 3개월 주가와 14일 RSI를 표시합니다.";
const followUp = "이 Canvas의 두 블록은 어떤 데이터를 보여줘?";
const followUpAnswer = "현재 Canvas에는 NVDA 가격과 RSI 블록이 있습니다.";
const selectedQuestion = "선택한 RSI 블록은 무엇을 나타내나요?";
const selectedAnswer = "선택한 블록은 NVDA의 상대강도지수를 나타냅니다.";
const comparisonQuestion = "선택한 표 두 개의 차이점은 무엇인가요?";
const comparisonAnswer = "두 표는 같은 종목의 공시를 서로 다른 관점에서 비교합니다.";
const editQuestion = "선택한 표 두 개에 비교 기준을 표시해 줘";
const titles = ["분기 매출", "공시 비교"];
const reports = ["firstReport", "secondReport"];
const section = 'Card([ResearchCanvasData("sec", report)])';
const initialProgram = [
  "root = Col([firstReport, secondReport, controls])",
  '$ticker = "AAPL"',
  'report = Query("research_canvas_sec", {ticker:$ticker}, {rows:[]})',
  ...reports.map(name => `${name} = ${section}`),
  'controls = Card([SymbolSearch($ticker, [])])',
].join("\n");

test("restores legacy inline chat fields and saves edits with the canonical names", async ({ page }) => {
  const draft = await mockCanvasDrafts(page, { firstThreadId: threadId });
  const storageKey = "research-canvas-v1";
  const program = [
    "root = Col([note])",
    "$period = 14",
    'note = Card([Title("저장된 인라인 답변"), Slider($period, 10, 30, 1, "인라인 기간")])',
  ].join("\n");
  await page.addInitScript(({ key, inlineProgram }) => {
    if (localStorage.getItem(key)) return;
    localStorage.setItem(key, JSON.stringify([{
      id: "inline-chat-legacy", title: "인라인 채팅 저장본", blocks: [],
      conversation: [{ id: "legacy-turn", question: "기간을 고를 수 있게 해줘", answerProgram: inlineProgram, answerState: { $period: 19 } }],
    }]));
  }, { key: storageKey, inlineProgram: program });
  await page.goto("/research-canvas?id=inline-chat-legacy");

  const chat = page.getByRole("complementary", { name: "분석 대화" });
  const inline = chat.getByRole("region", { name: "저장된 인라인 답변", exact: true });
  const slider = inline.getByRole("slider", { name: "인라인 기간" });
  await expect(slider).toHaveAttribute("aria-valuenow", "19");
  await expect(slider).toBeEnabled();
  await slider.press("ArrowRight");

  const readSavedTurn = () => draft.drafts.get(threadId)?.document.conversation[0];
  await expect.poll(readSavedTurn).toMatchObject({ inlineChatProgram: program, inlineChatState: { $period: 20 } });
  const saved = await readSavedTurn();
  expect(saved).not.toHaveProperty("answerProgram");
  expect(saved).not.toHaveProperty("answerState");

  await reloadAndOpenSavedCanvas(page);
  await expect(slider).toHaveAttribute("aria-valuenow", "20");
  await inline.getByRole("button", { name: "캔버스에 추가", exact: true }).click();
  await expect(page.getByRole("region", { name: "분석 캔버스" }).getByRole("slider", { name: "인라인 기간" })).toBeVisible();
  await expect(slider).toBeVisible();
});

async function installFixture(page: Page, { pauseFirstRun = false, initial }: { pauseFirstRun?: boolean; initial?: ResearchCanvas } = {}) {
  const tickerRequests: string[] = [];
  const runs: {
    input: DraftRunInput & {
      canvas?: { id: string; title: string; statement: string; parentId?: string; query?: Query; queryIsCurrent?: boolean }[];
      contextMode?: string;
    };
    assistant_id: string;
  }[] = [];
  let releaseRun!: () => void;
  const pausedRun = new Promise<void>(resolve => { releaseRun = resolve; });

  await page.route("**/api/fastapi-langgraph/**", async route => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith(`/threads/${threadId}`)) return route.fulfill({ json: { status: "idle" } });
    if (url.pathname.endsWith("/runs/stream")) {
      const request = route.request().postDataJSON() as (typeof runs)[number];
      runs.push(request);
      const editing = request.input.question === editQuestion;
      if (editing || (pauseFirstRun && runs.length === 1)) await pausedRun;
      const answer = request.input.question === followUp ? followUpAnswer
        : request.input.question === selectedQuestion ? selectedAnswer
        : request.input.question === comparisonQuestion ? comparisonAnswer
        : editing ? "두 표를 수정했습니다." : "공시 표 두 개를 준비했습니다.";
      const existing = canvasStatements(draft.drafts.get(threadId)?.document.program ?? "");
      const patch: CanvasPatch = editing
        ? { type: "patch", selectedIds: request.input.selectedIds, program: reports.map(name => {
          const card = existing.get(name);
          if (!card?.endsWith("])")) throw new Error(`Missing report Card: ${name}`);
          return `${name} = ${card.slice(0, -2)}, Text("수정된 비교 기준")])`;
        }).join("\n") }
        : { type: "patch", program: initialProgram, blocks: [
          ...reports.map((statement, index) => ({ statement, title: titles[index], query: { type: "sec" as const, ticker: "AAPL" } })),
          { statement: "controls", title: "분석 대상" },
        ] };
      const inlineChatProgram = request.input.question === selectedQuestion ? [
        "root = Col([rsiNote, sourceNote])",
        'rsiNote = Card([Title("RSI 해석"), Text("상대강도지수 기준 설명")])',
        'sourceNote = Card([Title("참고 자료"), Text("완료 봉 기준")])',
      ].join("\n") : undefined;
      const patches = editing || request.input.question === question ? [patch] : [];
      const summary = request.input.question === question ? reasoningSummary : undefined;
      draft.commit(threadId, request.input, answer, {
        patches, inlineChatProgram, activities: summary ? [
          { type: "status", message: "공시를 확인했습니다." },
          { type: "reasoning_summary", id: "reasoning-1", summary },
          { type: "tool", id: "sec", name: "SEC 공시 조회", status: "success" },
          { type: "tool", id: "price", name: "가격 조회", status: "error" },
          { type: "reasoning_summary", id: "reasoning-2", summary: followUpSummary },
        ] : undefined,
      });
      const events: [string, unknown][] = [
        ["metadata", { run_id: `research-canvas-fixture-${runs.length}` }],
        ["custom", { type: "status", message: "공시를 확인했습니다." }],
        ...(request.input.question === question ? [
          ["custom", { type: "reasoning_summary", id: "reasoning-1", summary }],
          ["custom", { type: "status", message: "공시 조회 중", activity: { id: "sec", name: "SEC 공시 조회", status: "running" } }],
          ["custom", { type: "status", message: "공시 조회 완료", activity: { id: "sec", name: "SEC 공시 조회", status: "success" } }],
          ["custom", { type: "status", message: "가격 조회 실패", activity: { id: "price", name: "가격 조회", status: "error" } }],
          ["custom", { type: "reasoning_summary", id: "reasoning-2", summary: followUpSummary }],
        ] as [string, unknown][] : []),
        ...patches.map((patch): [string, unknown] => ["custom", patch]),
        ...(inlineChatProgram ? [["custom", { type: "answer", message: answer, program: inlineChatProgram }] as [string, unknown]] : []),
        ["custom", { type: "done", answer }],
      ];
      return route.fulfill({
        contentType: "text/event-stream",
        body: events.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join(""),
      });
    }
    if (url.pathname.endsWith("/research-canvas/data/symbols")) {
      const match = url.searchParams.get("q")?.toLowerCase();
      return route.fulfill({ json: match === "nvidia" ? [{ ticker: "NVDA", name: "NVIDIA" }] : [] });
    }
    if (url.pathname.endsWith("/research-canvas/data/sec")) {
      const ticker = url.searchParams.get("ticker") ?? "";
      tickerRequests.push(ticker);
      return route.fulfill({ json: {
        source: "SEC EDGAR",
        asOf: "2026-02-21",
        rows: [{
          metric: "revenue", label: `${ticker} 매출`, periodEnd: "2026-01-31", filed: "2026-02-21",
          value: ticker === "NVDA" ? 211 : 120, unit: "USD", form: "10-Q", accession: "fixture",
        }],
      } });
    }
    return route.fulfill({ status: 404, json: { detail: url.pathname } });
  });

  const draft = await mockCanvasDrafts(page, { firstThreadId: threadId, initial });
  return { ...draft, releaseRun, runs, tickerRequests };
}

test("starters and topics fill an editable question before the user submits it", async ({ page }) => {
  const fixture = await installFixture(page);
  await page.goto("/research-canvas");

  const input = page.getByRole("textbox", { name: "어떤 분석을 시작할까요?" });
  const starterQuestion = "AAPL 분기 매출을 표로 보여줘";
  const starters = page.getByRole("list", { name: "대표 질문" });
  await expect(starters.getByRole("button")).toHaveCount(3);
  const starter = starters.getByRole("button", { name: `${starterQuestion} 질문에 넣기` });
  await starter.click();
  await expect(input).toHaveValue(starterQuestion);
  await expect(input).toBeFocused();
  expect(fixture.runs).toHaveLength(0);
  expect(fixture.writes).toHaveLength(0);

  const topics = page.getByRole("region", { name: "주제별 캔버스" });
  await expect(topics).toBeHidden();
  await page.locator("summary").filter({ hasText: /^주제별 캔버스$/ }).click();
  await topics.getByRole("button", { name: /^글로벌 유동성 대시보드 예제/ }).click();
  await expect(input).toHaveValue(/최근 13주의 연준 순유동성/);
  await expect(input).toBeFocused();
  expect(fixture.runs).toHaveLength(0);
  const editedQuestion = `${await input.inputValue()} 출처도 표시해 줘.`;
  await input.fill(editedQuestion);
  await page.getByRole("button", { name: "캔버스 만들기", exact: true }).click();

  await expect.poll(() => fixture.runs.length).toBe(1);
  const request = fixture.runs[0];
  expect(request.assistant_id).toBe("research_canvas_agent");
  expect(request.input.question).toBe(editedQuestion);
  expect(request.input).not.toHaveProperty("workbook");
  expect(request.input).not.toHaveProperty("ticker");
  expect(fixture.writes[0].changes).not.toHaveProperty("ticker");
  expect(fixture.writes[0].changes).not.toHaveProperty("state.$ticker");
  expect(request.input).toMatchObject({ expectedRevision: 1, turnId: expect.any(String) });
  await expect(page.getByRole("log")).toContainText(request.input.question);
  await expect(page.getByRole("img", { name: "추론 요약" })).toHaveCount(0);
});

test("opening restored run activity shows reasoning summaries without a second toggle", async ({ page }) => {
  const fixture = await installFixture(page);
  await page.goto("/research-canvas");
  const chat = page.getByRole("log", { name: "질문 및 답변" });
  await page.getByRole("textbox", { name: "어떤 분석을 시작할까요?" }).fill(question);
  await page.getByRole("button", { name: "캔버스 만들기", exact: true }).click();
  await expect(chat.getByText("공시 표 두 개를 준비했습니다.")).toBeVisible();
  expect(fixture.drafts.get(threadId)?.document.conversation[0]?.activities).toContainEqual({
    type: "reasoning_summary", id: "reasoning-1", summary: reasoningSummary,
  });
  await reloadAndOpenSavedCanvas(page);
  const toggle = chat.getByRole("button", { name: "실행 활동", exact: true });
  await expect(chat.getByText(reasoningSummary, { exact: true })).toBeHidden();
  await toggle.press("Enter");
  const steps = chat.getByRole("list", { name: "실행 단계" });
  await expect(steps.getByRole("img", { name: "추론 요약" })).toHaveCount(2);
  await expect(steps.getByText("추론 요약", { exact: true })).toHaveCount(0);
  await expect(steps.getByText(reasoningSummary, { exact: true })).toBeVisible();
  await expect(steps.getByText(followUpSummary, { exact: true })).toBeVisible();
  await expect(chat.getByText("공시 표 두 개를 준비했습니다.")).toBeVisible();
  await toggle.press("Enter");
  await expect(chat.getByText(followUpSummary, { exact: true })).toBeHidden();
});

test("reconciles a disconnected stream with the completed server turn", async ({ page }) => {
  const referenceTitle = "참고 패널";
  const recoveryQuestion = "참고 패널을 보완해 줘";
  const recoveryAnswer = "참고 패널을 보완했습니다.";
  const activityMessage = "참고 패널을 확인했습니다.";
  const snapshot = indexCanvasProgram({ blocks: [] }, [
    "root = Col([reference])",
    'reference = Card([Title("참고 패널"), Text("초기 내용")])',
  ].join("\n"));
  const fixture = await mockCanvasDrafts(page, { initial: {
    ...snapshot, id: "disconnected-stream", threadId, title: "연결 복구 검증", conversation: [],
  } });
  let input: DraftRunInput | undefined;
  let running = false;
  let runRequests = 0;
  let statusChecks = 0;
  await page.route(`**/api/fastapi-langgraph/threads/${threadId}`, route => {
    if (running && ++statusChecks === 1) return route.fulfill({ status: 503, json: { detail: "잠시 후 다시 확인" } });
    return route.fulfill({ json: { status: running ? "busy" : "idle" } });
  });
  await page.route(`**/api/fastapi-langgraph/threads/${threadId}/runs/stream`, route => {
    runRequests++;
    input = route.request().postDataJSON().input as DraftRunInput;
    running = true;
    return route.fulfill({
      contentType: "text/event-stream",
      body: 'event: metadata\ndata: {"run_id":"disconnected-run"}\n\n'
        + `event: custom\ndata: ${JSON.stringify({ type: "status", message: activityMessage })}\n\n`,
    });
  });
  await page.goto(`/research-canvas?thread=${threadId}`);
  await page.getByRole("button", { name: referenceTitle, exact: true }).click();
  const chat = page.getByRole("complementary", { name: "분석 대화" });
  const log = chat.getByRole("log", { name: "질문 및 답변" });
  await chat.getByRole("textbox", { name: "새 블록 추가 또는 질문" }).fill(recoveryQuestion);
  await chat.getByRole("button", { name: "보내기", exact: true }).click();
  await expect(log.getByText("연결이 끊겨 서버에서 실행 결과를 확인하고 있습니다.")).toBeVisible();
  await expect.poll(() => statusChecks).toBeGreaterThanOrEqual(2);
  const composer = chat.getByRole("textbox", { name: "새 블록 추가 또는 질문" });
  await expect(composer).toBeDisabled();
  await expect(composer).toHaveValue("");
  await expect(log.getByRole("alert")).toHaveCount(0);
  expect(input).toMatchObject({ question: recoveryQuestion, turnId: expect.any(String), selectedIds: [snapshot.blocks[0].id] });

  fixture.commit(threadId, input!, recoveryAnswer, {
    patches: [{
      type: "patch", selectedIds: input!.selectedIds,
      program: 'reference = Card([Title("참고 패널"), Text("완료 내용")])',
    }],
    inlineChatProgram: [
      "root = Col([inline])",
      "$period = 14",
      'inline = Card([Title("복원된 인라인 답변"), Slider($period, 10, 30, 1, "인라인 기간")])',
    ].join("\n"),
    activities: [{ type: "status", message: activityMessage }],
  });
  running = false;

  await expect(log.getByText(recoveryAnswer, { exact: true })).toBeVisible();
  await expect(composer).toBeEnabled();
  await expect(composer).toHaveValue("");
  expect(runRequests).toBe(1);
  await expect(log.getByRole("alert")).toHaveCount(0);
  await expect(page.getByText("완료 내용", { exact: true })).toBeVisible();
  await expect(log.getByText(recoveryQuestion)).toHaveCount(1);
  await expect(log.getByRole("list", { name: "참조 블록" }).getByRole("listitem")).toHaveText(referenceTitle);
  expect(fixture.drafts.get(threadId)?.document.conversation.map(turn => turn.id)).toEqual([input!.turnId]);

  const slider = log.getByRole("slider", { name: "인라인 기간" });
  await expect(slider).toBeEnabled();
  await slider.press("ArrowRight");
  await expect.poll(() => fixture.drafts.get(threadId)?.document.conversation[0]?.inlineChatState).toEqual({ $period: 15 });
  await reloadAndOpenSavedCanvas(page);
  await expect(slider).toHaveAttribute("aria-valuenow", "15");
  await expect(log.getByText(recoveryQuestion)).toHaveCount(1);
  await log.getByRole("button", { name: "실행 활동", exact: true }).click();
  await expect(log.getByText(activityMessage, { exact: true })).toBeVisible();
});

test("Enter sends the question and the canvas lock notice waits for blocks", async ({ page }) => {
  const fixture = await installFixture(page, { pauseFirstRun: true });
  await page.goto("/research-canvas");
  const home = page.getByRole("textbox", { name: "어떤 분석을 시작할까요?" });
  const notice = page.getByText(/AI가 실행 중입니다/);
  try {
    await home.fill(question);
    await home.press("Shift+Enter");
    await expect(home).toHaveValue(`${question}\n`);
    await home.dispatchEvent("keydown", { key: "Enter", isComposing: true });
    await expect(home).toHaveValue(`${question}\n`);
    expect(fixture.runs).toHaveLength(0);
    await home.press("Enter");
    await expect.poll(() => fixture.runs.length).toBe(1);
    expect(fixture.runs[0].input.question).toBe(question);
    const canvas = page.getByRole("region", { name: "분석 캔버스" });
    await expect(canvas.getByText("대화에서 만든 차트와 표가 여기에 표시됩니다.")).toBeVisible();
    await expect(notice).toHaveCount(0);
  } finally {
    fixture.releaseRun();
  }

  await expect(page.getByText("공시 표 두 개를 준비했습니다.")).toBeVisible();
  const chat = page.getByRole("textbox", { name: "새 블록 추가 또는 질문" });
  await chat.fill("이 표를 설명해 줘.");
  await chat.press("Shift+Enter");
  await chat.press("KeyA");
  await expect(chat).toHaveValue("이 표를 설명해 줘.\na");
  await chat.press("Enter");
  await expect.poll(() => fixture.runs.length).toBe(2);
  expect(fixture.runs[1].input.question).toBe("이 표를 설명해 줘.\na");
});

test("Research Canvas answers about two selected blocks, edits them atomically, and refreshes on reopen", async ({ page }) => {
  const fixture = await installFixture(page);
  await page.setViewportSize({ width: 1600, height: 1000 });
  await page.goto("/research-canvas");
  await expect(page.getByRole("heading", { name: "분석을 한 캔버스에서." })).toBeVisible();
  await page.getByRole("textbox", { name: "어떤 분석을 시작할까요?" }).fill(question);
  await page.getByRole("button", { name: "캔버스 만들기", exact: true }).click();
  await expect(page.getByRole("heading", { name: question })).toBeVisible();
  await expect(page.getByText("AAPL 매출", { exact: true })).toHaveCount(2);
  await expect(page.locator(".research-canvas-source").filter({ hasText: "SEC EDGAR" }).filter({ hasText: "기준일 2026-02-21" })).toHaveCount(2);

  const actions = page.getByRole("button", { name: "캔버스 작업", exact: true });
  const saved = page.getByRole("button", { name: "저장된 캔버스", exact: true });
  const ticker = page.getByRole("button", { name: /^연결 종목(?: |$)/ });
  const first = page.getByRole("button", { name: titles[0], exact: true });
  const second = page.getByRole("button", { name: titles[1], exact: true });
  const chat = page.getByRole("complementary", { name: "분석 대화" });
  const log = chat.getByRole("log", { name: "질문 및 답변" });
  const composer = chat.getByRole("textbox", { name: "새 블록 추가 또는 질문" });
  const send = chat.getByRole("button", { name: "보내기", exact: true });
  const edited = page.getByText("수정된 비교 기준", { exact: true });
  const pin = page.getByRole("group", { name: `${titles[0]} 블록 도구`, exact: true })
    .getByRole("button", { name: "고정", exact: true });
  await first.hover();
  await pin.click();
  await first.click();
  await second.click({ modifiers: ["Meta"] });
  await expect(first).toHaveAttribute("aria-pressed", "true");
  await expect(second).toHaveAttribute("aria-pressed", "true");
  await second.press("Space");
  await expect(first).toHaveAttribute("aria-pressed", "true");
  await expect(second).toHaveAttribute("aria-pressed", "false");
  await second.press("Enter");
  await expect(first).toHaveAttribute("aria-pressed", "true");
  await expect(second).toHaveAttribute("aria-pressed", "true");

  await expect(chat.getByRole("list", { name: "참조 블록" }).getByRole("listitem")).toHaveCount(2);
  await expect(send).toHaveCount(1);
  await expect(send).toHaveText("");
  await expect(chat.getByRole("button", { name: /^선택 블록/ })).toHaveCount(0);
  await composer.fill(comparisonQuestion);
  await send.click();
  await expect(log.getByText(comparisonAnswer)).toBeVisible();
  const asked = fixture.runs[1].input;
  expect(asked.question).toBe(comparisonQuestion);
  expect(asked.contextMode).toBe("auto");
  expect(asked.selectedIds).toHaveLength(2);
  expect(new Set(asked.selectedIds).size).toBe(2);
  expect(asked.canvas?.filter(block => asked.selectedIds?.includes(block.id)).map(block => block.title)).toEqual(titles);
  await expect(log.getByRole("list", { name: "참조 블록" }).getByRole("listitem")).toHaveText(titles);
  await expect(page.getByRole("region", { name: "분석 캔버스" }).getByRole("article")).toHaveCount(5);
  await expect(page.getByText("AAPL 매출", { exact: true })).toHaveCount(2);
  await expect(edited).toHaveCount(0);
  await expect(first).toHaveAttribute("aria-pressed", "true");
  await expect(second).toHaveAttribute("aria-pressed", "true");

  await composer.fill(editQuestion);
  await send.click();
  const notice = page.getByRole("region", { name: "분석 캔버스" }).getByText(/AI가 실행 중입니다/);
  try {
    await expect(notice).toBeVisible();
    const pending = chat.getByRole("status").filter({ hasText: "실행을 준비하고 있습니다…" });
    await expect(pending).toBeVisible();
    await expect(chat.getByRole("button", { name: "취소", exact: true })).toBeVisible();
    await expect(first).toBeDisabled();
    await expect(actions).toBeDisabled();
    await expect(saved).toBeDisabled();
    await expect(ticker).toBeDisabled();
    await expect(edited).toHaveCount(0);
    await expect.poll(() => fixture.runs.length).toBe(3);
    const submitted = fixture.runs[2].input;
    expect(submitted.question).toBe(editQuestion);
    expect(submitted.contextMode).toBe("auto");
    expect(submitted.selectedIds).toEqual(asked.selectedIds);
    expect(submitted.canvas).toEqual(asked.canvas);
  } finally {
    fixture.releaseRun();
  }

  await expect(edited).toHaveCount(2);
  await expect(notice).toHaveCount(0);
  await expect(log.getByRole("list", { name: "참조 블록" }).getByRole("listitem")).toHaveText([...titles, ...titles]);
  await expect(page.getByRole("button", { name: "고정 해제", exact: true })).toBeVisible();
  await actions.click();
  await page.getByRole("menuitem", { name: "되돌리기", exact: true }).click();
  await expect(edited).toHaveCount(0);
  await expect(page.getByText("AAPL 매출", { exact: true })).toHaveCount(2);
  await actions.click();
  await page.getByRole("menuitem", { name: "다시 실행", exact: true }).click();
  await expect(edited).toHaveCount(2);

  await page.getByRole("textbox", { name: "종목 검색", exact: true }).fill("Nvidia");
  await page.getByRole("button", { name: "NVDA · NVIDIA" }).click();
  await expect(ticker).toHaveAccessibleName("연결 종목 NVDA");
  await expect(page.getByText("NVDA 매출", { exact: true })).toHaveCount(2);
  const fetched = fixture.tickerRequests.filter(ticker => ticker === "NVDA").length;
  expect(fetched).toBeGreaterThanOrEqual(1);

  const researchCanvasUrl = page.url();
  await page.getByRole("button", { name: "새 캔버스" }).click();
  await expect(page.getByRole("heading", { name: "분석을 한 캔버스에서." })).toBeVisible();
  await page.getByRole("combobox", { name: "저장된 캔버스" }).selectOption({ label: question });
  await expect(page).toHaveURL(researchCanvasUrl);
  await expect(edited).toHaveCount(2);
  await expect(ticker).toHaveAccessibleName("연결 종목 NVDA");
  await expect(page.getByText("NVDA 매출", { exact: true })).toHaveCount(2);
  await expect.poll(() => fixture.tickerRequests.filter(ticker => ticker === "NVDA").length).toBeGreaterThanOrEqual(fetched + 1);
  expect(fixture.threadCreations()).toBe(1);

  await page.evaluate(() => localStorage.removeItem("research-canvas-v1"));
  await page.goto(`/research-canvas?thread=${threadId}`);
  await expect(page.getByRole("heading", { name: question })).toBeVisible();
  await expect(page.getByText("NVDA 매출", { exact: true })).toHaveCount(2);
  await expect(edited).toHaveCount(2);
  await expect(log.getByRole("list", { name: "참조 블록" }).getByRole("listitem")).toHaveText([...titles, ...titles]);
  const firstTurn = page.getByRole("log").locator(".research-canvas-chat-turn").filter({ hasText: question });
  const activity = firstTurn.getByRole("button", { name: "실행 활동", exact: true });
  await expect(activity).toHaveAttribute("aria-expanded", "false");
  await activity.click();
  const steps = firstTurn.getByRole("list", { name: "실행 단계" });
  await expect(steps.locator(":scope > li")).toHaveText([
    "공시를 확인했습니다.",
    reasoningSummary,
    followUpSummary,
  ]);
  await firstTurn.getByText("도구 실행 기록").press("Enter");
  await expect(firstTurn.getByRole("list", { name: "도구 호출 목록" }).getByRole("listitem")).toHaveText([
    "SEC 공시 조회 완료",
    "가격 조회 실패",
  ]);
});

test("saved Research Canvas keeps the Canvas on the left and its conversation and composer on the right", async ({ page }) => {
  const fixture = await installFixture(page);
  await page.setViewportSize({ width: 1440, height: 940 });
  await page.addInitScript(({ threadId, previousQuestion, previousAnswer }) => {
    const key = "analysis-desk-v1";
    if (localStorage.getItem(key)) return;
    localStorage.setItem(key, JSON.stringify([{
      id: "legacy-nvda-desk",
      title: "NVDA 기술적 분석",
      ticker: "NVDA",
      threadId,
      blocks: [
        { id: "nvda-price", title: "NVDA 주가", program: 'root = Col([Text("NVDA 가격 패널")])', pinned: false, layout: { x: 0, y: 0, w: 12, h: 8 } },
        { id: "nvda-rsi", title: "NVDA RSI", program: 'root = Col([Text("NVDA RSI 패널")])', pinned: false, layout: { x: 12, y: 0, w: 12, h: 8 } },
      ],
      conversation: [{ question: previousQuestion, answer: previousAnswer }],
    }]));
  }, { threadId, previousQuestion, previousAnswer });
  await page.goto("/desk?id=legacy-nvda-desk");
  await expect(page).toHaveURL(new RegExp(`/research-canvas\\?id=legacy-nvda-desk&thread=${threadId}$`));

  const canvas = page.getByRole("region", { name: "분석 캔버스" });
  const chat = page.getByRole("complementary", { name: "분석 대화" });
  const log = chat.getByRole("log", { name: "질문 및 답변" });
  const composer = chat.getByRole("textbox", { name: "새 블록 추가 또는 질문" });
  await expect(canvas.getByRole("button", { name: "NVDA 주가", exact: true })).toBeVisible();
  await expect(canvas.getByRole("button", { name: "NVDA RSI", exact: true })).toBeVisible();
  await expect(log.getByText(previousQuestion)).toBeVisible();
  await expect(log.getByText(previousAnswer)).toBeVisible();
  await expect(page.getByText(previousAnswer)).toHaveCount(1);
  await expect(canvas.getByText(previousAnswer)).toHaveCount(0);

  const left = await canvas.boundingBox();
  const right = await chat.boundingBox();
  const input = await composer.boundingBox();
  expect(left!.x + left!.width).toBeLessThanOrEqual(right!.x + 1);
  expect(Math.abs(left!.y - right!.y)).toBeLessThan(12);
  expect(input!.x).toBeGreaterThanOrEqual(right!.x);
  expect(input!.y).toBeGreaterThan(right!.y + right!.height / 2);

  const divider = page.getByRole("separator", { name: "캔버스와 분석 대화 너비 조절" });
  await expect(divider).toHaveAttribute("aria-orientation", "vertical");
  const drag = (await divider.boundingBox())!;
  const x = drag.x + drag.width / 2;
  const y = drag.y + drag.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x - 210, y, { steps: 10 });
  await page.mouse.up();
  await expect.poll(async () => (await chat.boundingBox())!.width).toBeGreaterThan(right!.width + 150);
  await expect.poll(async () => (await canvas.boundingBox())!.width).toBeLessThan(left!.width - 150);

  const expanded = (await chat.boundingBox())!.width;
  await divider.press("ArrowRight");
  await expect.poll(async () => (await chat.boundingBox())!.width).toBeLessThan(expanded);
  await divider.dblclick();
  await expect.poll(async () => Math.abs((await chat.boundingBox())!.width - right!.width)).toBeLessThan(2);

  await composer.fill(followUp);
  await chat.getByRole("button", { name: "보내기", exact: true }).click();
  await expect(log.getByText(followUp)).toBeVisible();
  await expect(log.getByText(followUpAnswer)).toBeVisible();
  await expect(canvas.getByRole("article")).toHaveCount(2);
  expect(fixture.threadCreations()).toBe(0);
  expect(fixture.runs[0].assistant_id).toBe("research_canvas_agent");
  expect(fixture.runs[0].input).toMatchObject({
    question: followUp,
    contextMode: "auto",
    canvas: [{ id: "nvda-price", title: "NVDA 주가" }, { id: "nvda-rsi", title: "NVDA RSI" }],
    turnId: expect.any(String),
    expectedRevision: 1,
  });

  for (const field of ["program", "state", "history"]) {
    expect(fixture.runs[0].input).not.toHaveProperty(field);
  }
  await canvas.getByRole("button", { name: "NVDA RSI", exact: true }).click();
  await composer.fill(selectedQuestion);
  await chat.getByRole("button", { name: "보내기", exact: true }).click();
  await expect(log.getByText(selectedAnswer)).toBeVisible();
  expect(fixture.runs[1].input).toMatchObject({
    question: selectedQuestion,
    contextMode: "auto",
    selectedIds: ["nvda-rsi"],
  });
  await expect(canvas.getByRole("article")).toHaveCount(2);

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(divider).toHaveCount(0);
  await reloadAndOpenSavedCanvas(page);
  const navigation = page.getByRole("navigation", { name: "작업 영역 전환" });
  const mobileChat = navigation.getByRole("button", { name: "대화", exact: true });
  const mobileCanvas = navigation.getByRole("button", { name: "캔버스", exact: true });
  await expect(chat).toHaveCount(0);
  const share = canvas.getByRole("button", { name: "공유", exact: true });
  await expect(share).toBeInViewport();
  await mobileChat.click();
  await expect(chat.getByRole("heading", { name: "분석 대화" })).toBeInViewport();
  await expect(log.getByText(followUpAnswer)).toBeVisible();
  const narrowChat = await chat.boundingBox();
  expect(narrowChat!.x + narrowChat!.width).toBeLessThanOrEqual(391);
  await mobileCanvas.click();
  await expect(canvas.getByRole("heading", { name: "NVDA 기술적 분석" })).toBeInViewport();

  await page.setViewportSize({ width: 1440, height: 900 });

  const inline = chat.getByRole("region", { name: "RSI 해석", exact: true });
  await inline.getByRole("button", { name: "캔버스에 추가", exact: true }).click();
  await expect(canvas.getByText("상대강도지수 기준 설명", { exact: true })).toBeVisible();
  await expect(canvas.getByText("완료 봉 기준", { exact: true })).toHaveCount(0);
  await expect(inline).toBeVisible();
  await reloadAndOpenSavedCanvas(page);
  await expect(canvas.getByText("상대강도지수 기준 설명", { exact: true })).toBeVisible();
  await expect(chat.getByRole("region", { name: "참고 자료", exact: true })).toBeVisible();
});

test("reloads the latest draft when a local edit conflicts with a newer revision", async ({ page }) => {
  const fixture = await mockCanvasDrafts(page, { firstThreadId: threadId, initial: {
    id: "concurrent", title: "원래 캔버스", ticker: "AAPL", threadId, blocks: [], conversation: [],
  } });
  await page.route("**/api/fastapi-langgraph/research-canvas/data/symbols?**", route => route.fulfill({ json: [] }));
  await page.goto(`/research-canvas?thread=${threadId}`);
  await expect(page.getByRole("heading", { name: "원래 캔버스", exact: true })).toBeVisible();
  const previous = fixture.drafts.get(threadId)!;
  fixture.drafts.set(threadId, { document: { ...previous.document, title: "다른 탭에서 저장한 캔버스" }, revision: 2 });

  await page.getByRole("button", { name: "연결 종목 AAPL" }).click();
  await page.getByRole("dialog", { name: "연결 종목 설정" }).getByLabel("연결 종목", { exact: true }).fill("NVDA");
  await page.getByRole("button", { name: "종목 적용", exact: true }).click();

  await expect(page.getByRole("heading", { name: "작업본 저장 충돌" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "원래 캔버스", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "편집을 버리고 서버 작업본 불러오기" }).click();
  await expect(page.getByRole("heading", { name: "다른 탭에서 저장한 캔버스" })).toBeVisible();
  await expect(page.getByRole("button", { name: "연결 종목 AAPL" })).toBeEnabled();
  expect(fixture.writes).toEqual([{ expectedRevision: 1, changes: { state: { $ticker: "NVDA" } } }]);
  const cached = await page.evaluate(() => JSON.parse(localStorage.getItem("research-canvas-v1") ?? "[]")[0]);
  expect(cached.state.$ticker).toBe("AAPL");
  expect(cached).not.toHaveProperty("ticker");
});

test("saves a common ticker through history and reopen while retaining fixed and independent queries", async ({ page }) => {
  const program = [
    "root = Col([common, fixed, peer])",
    '$ticker = "META"',
    '$peer = "INTC"',
    'common = Card([ResearchCanvasData("sec", commonData)])',
    'fixed = Card([ResearchCanvasData("sec", fixedData)])',
    'peer = Card([ResearchCanvasData("sec", peerData)])',
    'commonData = Query("research_canvas_sec", {ticker:$ticker}, {rows:[]})',
    'fixedData = Query("research_canvas_sec", {ticker:"AAPL"}, {rows:[]})',
    'peerData = Query("research_canvas_sec", {ticker:$peer}, {rows:[]})',
  ].join("\n");
  const draft = indexCanvasProgram({ blocks: [], ticker: "MSFT", state: { $ticker: "TSLA", $peer: "AMD" } }, program);
  const fixture = await installFixture(page, { initial: {
    ...draft, id: "ticker-compatibility", threadId, title: "종목 연결 검증", conversation: [],
  } });
  await page.goto(`/research-canvas?thread=${threadId}`);

  const ticker = page.getByRole("button", { name: /^연결 종목(?: |$)/ });
  const actions = page.getByRole("button", { name: "캔버스 작업", exact: true });
  await expect(ticker).toHaveAccessibleName("연결 종목 MSFT");
  await expect(page.getByText("MSFT 매출", { exact: true })).toBeVisible();
  await expect(page.getByText("AAPL 매출", { exact: true })).toBeVisible();
  await expect(page.getByText("AMD 매출", { exact: true })).toBeVisible();
  expect(fixture.writes).toHaveLength(0);

  await ticker.click();
  await page.getByRole("dialog", { name: "연결 종목 설정" }).getByLabel("연결 종목", { exact: true }).fill("NVDA");
  await page.getByRole("button", { name: "종목 적용", exact: true }).click();
  await expect(ticker).toHaveAccessibleName("연결 종목 NVDA");
  await expect(page.getByText("NVDA 매출", { exact: true })).toBeVisible();
  await expect(page.getByText("AAPL 매출", { exact: true })).toBeVisible();
  await expect(page.getByText("AMD 매출", { exact: true })).toBeVisible();
  expect(fixture.writes).toEqual([{ expectedRevision: 1, changes: { state: { $ticker: "NVDA", $peer: "AMD" } } }]);
  expect(fixture.drafts.get(threadId)?.document).not.toHaveProperty("ticker");

  await actions.click();
  await page.getByRole("menuitem", { name: "되돌리기", exact: true }).click();
  await expect(ticker).toHaveAccessibleName("연결 종목 MSFT");
  await actions.click();
  await page.getByRole("menuitem", { name: "다시 실행", exact: true }).click();
  await expect(ticker).toHaveAccessibleName("연결 종목 NVDA");

  await reloadAndOpenSavedCanvas(page);
  await expect(ticker).toHaveAccessibleName("연결 종목 NVDA");
  await expect(page.getByText("NVDA 매출", { exact: true })).toBeVisible();
  await expect(page.getByText("AAPL 매출", { exact: true })).toBeVisible();
  await expect(page.getByText("AMD 매출", { exact: true })).toBeVisible();
  expect(fixture.tickerRequests).not.toContain("TSLA");
  expect(fixture.tickerRequests).not.toContain("META");
  expect(fixture.tickerRequests).not.toContain("INTC");

  const chat = page.getByRole("complementary", { name: "분석 대화" });
  await chat.getByRole("textbox", { name: "새 블록 추가 또는 질문" }).fill("각 패널의 조회 종목은 무엇인가요?");
  await chat.getByRole("button", { name: "보내기", exact: true }).click();
  await expect.poll(() => {
    const blocks = fixture.runs[0]?.input.canvas ?? [];
    const parents = new Map(blocks.map(block => [block.id, block.statement]));
    return new Set(blocks.flatMap(block => {
      if (!block.queryIsCurrent || block.query?.type !== "sec") return [];
      const panel = block.parentId ? parents.get(block.parentId) : block.statement;
      return [`${panel}:${block.query.ticker}`];
    }));
  }).toEqual(new Set(["common:NVDA", "fixed:AAPL", "peer:AMD"]));
});
