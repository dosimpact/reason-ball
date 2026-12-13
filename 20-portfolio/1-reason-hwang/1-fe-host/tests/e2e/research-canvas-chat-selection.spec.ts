import { randomUUID } from "node:crypto";
import { expect, test } from "./fixtures/canvas-session";
import { indexCanvasProgram } from "../../src/_pages/research-canvas/model/canvas-program";
import { mockCanvasDrafts, type DraftRunInput } from "./fixtures/research-canvas-drafts";
import type { ResearchCanvas } from "../../src/_pages/research-canvas/model/research-canvas";

test("removing the active chat reference sends inline additions to the canvas root", async ({ page }) => {
  const threadId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
  const parentTitle = "시장 분석";
  const inlineTitle = "추가 해석";
  const canvasProgram = [
    "root = Col([analysis])",
    `analysis = Col([Title("${parentTitle}"), Text("기존 분석")])`,
  ].join("\n");
  const inlineChatProgram = [
    "root = Col([note])",
    `note = Card([Title("${inlineTitle}"), Text("인라인 분석")])`,
  ].join("\n");
  const indexed = indexCanvasProgram({ ticker: "", blocks: [] }, canvasProgram);
  const [parent] = indexed.blocks;
  const initial: ResearchCanvas = {
    ...indexed, id: "chat-selection", threadId, title: "분석 초안",
    conversation: [{
      id: "existing-turn",
      question: "분석을 더 설명해 줘",
      answer: "추가 분석입니다.",
      inlineChatProgram,
      selectedBlocks: [{ id: parent.id, title: parentTitle }],
    }],
  };
  let draft = { document: initial, revision: 1 };
  await page.route(`**/api/fastapi-langgraph/threads/${threadId}`, route => route.fulfill({ json: { status: "idle" } }));
  await page.route(`**/api/fastapi-langgraph/research-canvas/drafts/${threadId}`, route => {
    if (route.request().method() === "PATCH") {
      const { changes } = route.request().postDataJSON() as { changes: Partial<ResearchCanvas> };
      draft = { document: { ...draft.document, ...changes }, revision: draft.revision + 1 };
    }
    return route.fulfill({ json: draft });
  });
  await page.route("**/api/research-canvas/threads", route => route.fulfill({ json: { items: [initial] } }));
  await page.goto(`/research-canvas?id=${initial.id}`);

  const canvas = page.getByRole("region", { name: "분석 캔버스" });
  const chat = page.getByRole("complementary", { name: "분석 대화" });
  const log = chat.getByRole("log", { name: "질문 및 답변" });
  const historyReference = log.getByRole("list", { name: "참조 블록" }).getByRole("listitem");
  const block = canvas.getByRole("button", { name: parentTitle, exact: true });
  const composer = chat.getByRole("textbox", { name: "새 블록 추가 또는 질문" });
  const removeReference = chat.getByRole("button", { name: `${parentTitle} 선택 해제`, exact: true });

  await canvas.getByRole("article", { name: parentTitle, exact: true }).hover();
  await block.click();
  await expect(block).toHaveAttribute("aria-pressed", "true");
  await expect(chat.getByText(`추가 위치 · ${parentTitle}`, { exact: true })).toBeVisible();
  await composer.fill("작성 중인 질문");
  await removeReference.press("Enter");

  await expect(removeReference).toHaveCount(0);
  await expect(block).toHaveAttribute("aria-pressed", "false");
  await expect(composer).toBeFocused();
  await expect(composer).toHaveValue("작성 중인 질문");
  await expect(chat.getByText(/^참조 \d+ \/ 8개$/)).toHaveCount(0);
  await expect(historyReference).toHaveText(parentTitle);
  await expect(chat.getByText("추가 위치 · 캔버스 최상위", { exact: true })).toBeVisible();

  const inline = chat.getByRole("region", { name: inlineTitle, exact: true });
  await inline.getByRole("button", { name: "캔버스에 추가", exact: true }).click();
  const added = canvas.getByRole("article", { name: inlineTitle, exact: true });
  await expect(added).toBeVisible();
  await expect(added).not.toHaveAttribute("data-parent-id");
});

test("canvas blocks support single, toggle and bidirectional range selection", async ({ page }) => {
  const threadId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaab";
  const indexed = indexCanvasProgram({ ticker: "", blocks: [] }, [
    "root = Col([first, second, third, fourth])",
    'first = Card([Title("첫째"), Text("첫째 본문")])',
    'second = Card([Title("둘째"), Text("둘째 본문")])',
    'third = Card([Title("셋째"), Text("셋째 본문")])',
    'fourth = Card([Title("넷째"), Text("넷째 본문")])',
  ].join("\n"));
  const initial = { ...indexed, threadId, id: "multi-selection", title: "선택 검증", conversation: [] };
  await page.route(`**/api/fastapi-langgraph/research-canvas/drafts/${threadId}`, route =>
    route.fulfill({ json: { document: initial, revision: 1 } }));
  await page.route(`**/api/fastapi-langgraph/threads/${threadId}`, route => route.fulfill({ json: { status: "idle" } }));
  await page.goto(`/research-canvas?thread=${threadId}`);

  const canvas = page.getByRole("region", { name: "분석 캔버스" });
  const references = page.getByRole("list", { name: "참조 블록" }).getByRole("listitem");
  const block = (name: string) => canvas.getByRole("button", { name, exact: true });
  await block("첫째").click();
  await canvas.getByText("셋째 본문", { exact: true }).click({ modifiers: ["Control"] });
  await expect(references).toHaveText(["첫째", "셋째"]);
  await block("둘째").click({ button: "right", modifiers: ["Control"] });
  await expect(references).toHaveText(["첫째", "셋째"]);
  await block("첫째").click({ modifiers: ["Meta"] });
  await expect(references).toHaveText(["셋째"]);
  await block("넷째").click();
  await expect(references).toHaveText(["넷째"]);
  await canvas.getByText("둘째 본문", { exact: true }).click({ modifiers: ["Shift"] });
  await expect(references).toHaveText(["둘째", "셋째", "넷째"]);
  await block("셋째").click({ modifiers: ["Shift"] });
  await expect(references).toHaveText(["셋째", "넷째"]);
  await block("첫째").click();
  await block("셋째").click({ modifiers: ["Shift"] });
  await expect(references).toHaveText(["첫째", "둘째", "셋째"]);
});

test("opening a busy thread locks the canvas until its completed draft loads", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 720 });
  const threadId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaac";
  const indexed = indexCanvasProgram({ ticker: "", blocks: [] },
    'root = Col([note])\nnote = Card([Title("분석 메모"), Text("기존 본문")])');
  const initial = { ...indexed, threadId, id: "running-thread", title: "실행 검증", conversation: [] };
  let running = true;
  let releaseDraft!: () => void;
  const pendingDraft = new Promise<void>(resolve => { releaseDraft = resolve; });
  await page.route(`**/api/fastapi-langgraph/threads/${threadId}/runs?*`, route => route.fulfill({ status: 503 }));
  await page.route(`**/api/fastapi-langgraph/threads/${threadId}`, route =>
    route.fulfill({ json: { status: running ? "busy" : "idle" } }));
  await page.route(`**/api/fastapi-langgraph/research-canvas/drafts/${threadId}`, async route => {
    if (running) return route.fulfill({ json: { document: initial, revision: 1 } });
    await pendingDraft;
    return route.fulfill({ json: { document: { ...initial, title: "실행 완료" }, revision: 2 } });
  });
  await page.goto(`/research-canvas?thread=${threadId}`);

  const canvas = page.getByRole("region", { name: "분석 캔버스" });
  const notice = canvas.getByRole("status").filter({ hasText: "AI가 실행 중입니다" });
  const content = canvas.getByText("기존 본문", { exact: true });
  const block = canvas.getByRole("button", { name: "분석 메모", exact: true });
  await expect(notice).toBeVisible();
  await expect(canvas.getByRole("region", { name: "고정본 발행 및 PDF 준비 상태" })).toHaveCount(0);
  const publish = canvas.getByRole("button", { name: "고정본 발행", exact: true });
  await expect(publish).toBeDisabled();
  await expect(publish).not.toHaveAttribute("aria-describedby", "canvas-output-status");
  await expect(content).toBeVisible();
  await content.click({ force: true });
  await expect(canvas.getByRole("button", { name: "캔버스 작업" })).toBeDisabled();
  await expect(page.getByRole("list", { name: "참조 블록" })).toHaveCount(0);
  try {
    const draftRequested = page.waitForRequest(`**/research-canvas/drafts/${threadId}`);
    running = false;
    await draftRequested;
    const navigation = page.getByRole("navigation", { name: "작업 영역 전환" });
    await navigation.getByRole("button", { name: "대화", exact: true }).click();
    await expect(page.getByRole("complementary", { name: "분석 대화" })).toBeInViewport();
    await navigation.getByRole("button", { name: "캔버스", exact: true }).click();
    await expect(notice).toBeInViewport();
  } finally {
    releaseDraft();
  }
  await expect(canvas.getByRole("heading", { name: "실행 완료" })).toBeVisible();
  await expect(notice).toHaveCount(0);
  await canvas.getByRole("article", { name: "분석 메모", exact: true }).hover();
  await block.click();
  await expect(block).toHaveAttribute("aria-pressed", "true");
});

test("rejects over-limit toggles and ranges without changing the current selection", async ({ page }) => {
  const threadId = randomUUID();
  const names = Array.from({ length: 9 }, (_, index) => `panel${index + 1}`);
  const indexed = indexCanvasProgram({ ticker: "", blocks: [] }, [
    `root = Col([${names.join(", ")}])`,
    ...names.map((name, index) => `${name} = Card([Title("블록 ${index + 1}"), Text("본문")])`),
  ].join("\n"));
  await mockCanvasDrafts(page, { initial: {
    ...indexed, threadId, id: "selection-limit", title: "선택 제한", conversation: [],
  } });
  await page.route(`**/threads/${threadId}`, route => route.fulfill({ json: { status: "idle" } }));
  await page.goto(`/research-canvas?thread=${threadId}`);

  const canvas = page.getByRole("region", { name: "분석 캔버스" });
  const chat = page.getByRole("complementary", { name: "분석 대화" });
  const block = (number: number) => canvas.getByRole("button", { name: `블록 ${number}`, exact: true });
  const guidance = chat.getByText("참조는 최대 8개입니다. 범위를 좁히거나 참조를 해제하세요.");
  async function select(number: number, modifier?: "Shift" | "Control") {
    await canvas.getByRole("article", { name: `블록 ${number}`, exact: true }).hover();
    await block(number).click({ modifiers: modifier ? [modifier] : [] });
  }
  await select(1);
  await select(9, "Shift");
  await expect(guidance).toBeVisible();
  await expect(chat.getByText("참조 1 / 8개")).toBeVisible();
  await select(8, "Shift");
  await expect(chat.getByText("참조 8 / 8개")).toBeVisible();
  await expect(guidance).toHaveCount(0);
  await select(9, "Control");
  await expect(block(9)).toHaveAttribute("aria-pressed", "false");
  await expect(guidance).toBeVisible();
  await expect(chat.getByRole("list", { name: "참조 블록" }).getByRole("listitem")).toHaveCount(8);
  await select(8, "Control");
  await expect(guidance).toHaveCount(0);
  await select(9, "Control");
  await expect(block(9)).toHaveAttribute("aria-pressed", "true");
});

test("adds a removable quote to a draft question and sends the question and skills once", async ({ page }) => {
  const threadId = randomUUID();
  const indexed = indexCanvasProgram({ ticker: "", blocks: [] }, [
    "root = Col([note])",
    'note = Card([Title("분석"), Text("실적 근거 본문")])',
  ].join("\n"));
  const fixture = await mockCanvasDrafts(page, { initial: {
    ...indexed, threadId, id: "composer-quote", title: "근거 분석", conversation: [],
  } });
  await page.route(`**/threads/${threadId}`, route => route.fulfill({ json: { status: "idle" } }));
  await page.route("**/research-canvas/data/skills", route => route.fulfill({ json: [
    { id: "evidence-brief", label: "근거 브리핑", description: "결론과 출처를 연결합니다." },
  ] }));
  const runs: (DraftRunInput & { quote?: { id: string; text: string }; skillIds?: string[] })[] = [];
  await page.route(`**/threads/${threadId}/runs/stream`, async route => {
    const { input } = route.request().postDataJSON();
    runs.push(input);
    fixture.commit(threadId, input, "인용을 확인했습니다.");
    await route.fulfill({
      contentType: "text/event-stream",
      body: 'event: custom\ndata: {"type":"done","answer":"인용을 확인했습니다."}\n\n',
    });
  });
  await page.goto(`/research-canvas?thread=${threadId}`);
  const composer = page.getByRole("textbox", { name: "새 블록 추가 또는 질문" });
  const quote = page.getByRole("complementary", { name: "분석 대화" }).getByText("인용 · “실적 근거 본문”");
  const body = page.getByText("실적 근거 본문", { exact: true });
  const addQuote = page.getByRole("button", { name: "질문에 인용 추가" });
  const removeQuote = page.getByRole("button", { name: "인용 제거" });
  async function attachQuote() {
    await body.evaluate(node => {
      const range = document.createRange();
      range.selectNodeContents(node);
      const selection = window.getSelection()!;
      selection.removeAllRanges();
      selection.addRange(range);
      node.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
    });
    await addQuote.click();
  }

  await composer.fill("실적의 의미를 설명해 줘.");
  await page.getByRole("button", { name: "스킬", exact: true }).click();
  await page.getByRole("button", { name: /근거 브리핑/ }).click();
  await attachQuote();
  await expect(quote).toBeVisible();
  await expect(composer).toBeFocused();
  await removeQuote.click();
  await expect(quote).toHaveCount(0);
  await attachQuote();
  await expect(composer).toHaveValue("실적의 의미를 설명해 줘.");
  await expect(page.getByRole("button", { name: "근거 브리핑 스킬 제거" })).toBeVisible();
  expect(runs).toHaveLength(0);

  await composer.press("Enter");
  await expect(page.getByText("인용을 확인했습니다.", { exact: true })).toBeVisible();
  await expect(removeQuote).toHaveCount(0);
  expect(runs).toHaveLength(1);
  expect(runs[0]).toMatchObject({
    question: "실적의 의미를 설명해 줘.",
    quote: { id: indexed.blocks[0].id, text: "실적 근거 본문" },
    skillIds: ["evidence-brief"],
    selectedIds: [indexed.blocks[0].id],
  });

  await attachQuote();
  await expect(composer).toHaveValue("");
  await composer.press("Enter");
  await expect.poll(() => runs.length).toBe(2);
  expect(runs[1].quote?.text).toBe("실적 근거 본문");
  expect(runs[1].question).toBe("선택한 문장을 이 블록의 근거와 연결해서 설명해 줘.");
});
