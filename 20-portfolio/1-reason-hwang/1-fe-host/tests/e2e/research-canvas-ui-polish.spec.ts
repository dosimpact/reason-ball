import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "./fixtures/canvas-session";
import { mockCanvasDrafts } from "./fixtures/research-canvas-drafts";
import { indexCanvasProgram } from "../../src/_pages/research-canvas/model/canvas-program";

async function openDraft(page: Page, title = "캔버스 UI 점검") {
  const threadId = randomUUID();
  const fixture = await mockCanvasDrafts(page, { initial: {
    id: "ui-polish", threadId, title, ticker: "AAPL",
    program: 'root = Col([block])\nblock = CanvasItem("overview", "개요", [Text("분석 요약")])',
    blocks: [{ id: "overview", title: "개요", declaration: "block", pinned: false, layout: { x: 0, y: 0, w: 24, h: 8 } }],
    conversation: Array.from({ length: 18 }, (_, index) => ({
      question: `이전 질문 ${index + 1}`, answer: `이전 답변 ${index + 1}`,
    })),
  } });
  await page.route(`**/api/fastapi-langgraph/threads/${threadId}`, route => route.fulfill({ json: { status: "idle" } }));
  await page.goto(`/research-canvas?thread=${threadId}`);
  await expect(page.getByRole("heading", { name: title, exact: true })).toBeVisible();
  return fixture;
}

test("keeps the editor header on one line and groups navigation in the folder menu", async ({ page }) => {
  await openDraft(page, "장기 시장 전망과 시나리오별 실적 비교 ".repeat(6).trim());
  const header = page.locator(".research-canvas-document-header");
  await expect(page.locator(".research-canvas-top")).toHaveCount(0);
  for (const width of [1440, 390, 320]) {
    await page.setViewportSize({ width, height: 800 });
    await expect.poll(() => header.evaluate(node => node.getBoundingClientRect().height)).toBeLessThanOrEqual(52);
    expect(await header.evaluate(node => node.scrollWidth <= node.clientWidth)).toBe(true);
    await expect(header.getByRole("button", { name: "공유", exact: true })).toBeInViewport();
  }
  const folder = header.getByRole("button", { name: "저장된 캔버스" });
  await folder.press("Enter");
  await expect(page.getByRole("menuitem", { name: "라이브러리" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(folder).toBeFocused();
  await header.getByRole("button", { name: "캔버스 작업" }).click();
  await expect(page.getByRole("menuitem", { name: "로그아웃" })).toBeVisible();
  await page.keyboard.press("Escape");
  await folder.click();
  await page.getByRole("menuitem", { name: "새 캔버스" }).click();
  await expect(page.getByRole("heading", { name: "분석을 한 캔버스에서." })).toBeVisible();
});

test("gives the canvas more room while keeping narrow chat usable", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await openDraft(page);
  const canvas = page.getByRole("region", { name: "분석 캔버스" });
  const chat = page.getByRole("complementary", { name: "분석 대화" });
  const divider = page.getByRole("separator", { name: "캔버스와 분석 대화 너비 조절" });
  await expect(canvas).toHaveCSS("padding-inline-start", "12px");
  await expect(chat.getByRole("heading", { name: "분석 대화" })).toHaveCount(0);
  const log = chat.getByRole("log", { name: "질문 및 답변" });
  await expect.poll(async () => (await log.boundingBox())!.y - (await chat.boundingBox())!.y).toBeLessThanOrEqual(1);
  await expect(chat.locator("form.research-canvas-composer")).toHaveCSS("border-top-width", "0px");
  await expect(chat.getByRole("textbox", { name: "새 블록 추가 또는 질문" })).toHaveCSS("border-top-width", "1px");
  const width = () => chat.evaluate(node => node.clientWidth);
  const initial = await width();
  const handle = (await divider.boundingBox())!;
  await page.mouse.move(handle.x + handle.width / 2, handle.y + handle.height / 2);
  await page.mouse.down();
  await page.mouse.move(1430, handle.y + handle.height / 2, { steps: 8 });
  await page.mouse.up();
  await expect.poll(width).toBe(224);
  await chat.getByRole("textbox", { name: "새 블록 추가 또는 질문" }).fill("이전 답변을 요약해 주세요.");
  await expect(chat.getByRole("button", { name: "보내기", exact: true })).toBeInViewport({ ratio: 1 });
  expect(await chat.evaluate(node => node.scrollWidth)).toBe(224);
  await divider.dblclick();
  await expect.poll(width).toBe(initial);
});

test("moves focus between panes on mobile and follows the latest chat after resizing", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await openDraft(page);
  const log = page.getByRole("log", { name: "질문 및 답변" });
  const distanceFromBottom = () => log.evaluate(log => log.scrollHeight - log.clientHeight - log.scrollTop);
  await expect.poll(distanceFromBottom).toBeLessThanOrEqual(1);

  await page.setViewportSize({ width: 390, height: 720 });
  const navigation = page.getByRole("navigation", { name: "작업 영역 전환" });
  const canvasButton = navigation.getByRole("button", { name: "캔버스", exact: true });
  const chatButton = navigation.getByRole("button", { name: "대화", exact: true });
  const canvas = page.getByRole("region", { name: "분석 캔버스" });
  const chat = page.getByRole("complementary", { name: "분석 대화" });
  await expect(canvasButton).toHaveAttribute("aria-pressed", "true");
  await expect(chat).toHaveCount(0);
  const workbench = page.locator(".research-canvas-workbench");
  const paneFillsWorkbench = async (pane: typeof canvas) => {
    const [available, active] = await Promise.all([workbench.boundingBox(), pane.boundingBox()]);
    return !!available && !!active && Math.abs(active.y - available.y) <= 1
      && Math.abs(active.height - available.height) <= 1;
  };
  await expect.poll(() => paneFillsWorkbench(canvas)).toBe(true);
  await chatButton.press("Enter");
  await expect(chat).toBeFocused();
  const trigger = await page.locator('[data-slot="sidebar-trigger"]:visible').boundingBox();
  const leftButton = await canvasButton.boundingBox();
  const rightButton = await chatButton.boundingBox();
  expect(trigger!.x).toBeGreaterThanOrEqual(leftButton!.x + leftButton!.width);
  expect(trigger!.x + trigger!.width).toBeLessThanOrEqual(rightButton!.x);
  expect(trigger!.y).toBeGreaterThanOrEqual((await navigation.boundingBox())!.y);
  await expect.poll(() => paneFillsWorkbench(chat)).toBe(true);
  await expect(canvas).toHaveCount(0);
  await expect(chatButton).toHaveAttribute("aria-pressed", "true");
  await expect.poll(distanceFromBottom).toBeLessThanOrEqual(1);
  await canvasButton.press("Enter");
  await expect(canvas).toBeFocused();
  await chatButton.press("Enter");

  const firstQuestion = log.getByText("질문 이전 질문 1", { exact: true });
  await log.hover();
  await page.mouse.wheel(0, -10_000);
  await expect(firstQuestion).toBeInViewport();
  await expect.poll(distanceFromBottom).toBeGreaterThan(100);
  const scrollTop = () => log.evaluate(log => log.scrollTop);
  await page.mouse.wheel(0, 250);
  await expect.poll(scrollTop).toBe(250);
  await canvasButton.click();
  await expect(chat).toHaveCount(0);
  await chatButton.click();
  await expect.poll(scrollTop).toBe(250);
  await page.setViewportSize({ width: 390, height: 640 });
  await expect.poll(scrollTop).toBe(250);
});

test.describe("mobile touch", () => {
  test.use({ hasTouch: true });

  test("returns to the same reading position after composing a mobile block question", async ({ page }) => {
    const threadId = randomUUID();
    const names = Array.from({ length: 18 }, (_, i) => `item${i}`);
    const program = [
      `root = Col([${names.join(", ")}])`,
      ...names.map((name, i) => `${name} = Card([Title("항목 ${i}"), Text("분석 자료")])`),
    ].join("\n");
    await mockCanvasDrafts(page, { initial: {
      ...indexCanvasProgram({ ticker: "", blocks: [] }, program), threadId, id: "mobile-reading", title: "분석", conversation: [],
    } });
    await page.route(`**/api/fastapi-langgraph/threads/${threadId}`, route => route.fulfill({ json: { status: "idle" } }));
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`/research-canvas?thread=${threadId}`);
    const block = page.getByRole("article", { name: "항목 8", exact: true });
    const pane = page.getByRole("region", { name: "분석 캔버스", exact: true });
    const body = pane.getByRole("group", { name: "캔버스 본문", exact: true });
    const header = pane.locator(".research-canvas-document-header");
    const headerTop = await header.evaluate(node => node.getBoundingClientRect().top);
    await block.scrollIntoViewIfNeeded();
    await expect(pane).toHaveCSS("overflow", "clip");
    await expect(body).toHaveCSS("scrollbar-width", "none");
    expect(await body.evaluate(node => node.scrollTop)).toBeGreaterThan(0);
    expect(await pane.evaluate(node => node.scrollTop)).toBe(0);
    expect(await header.evaluate(node => node.getBoundingClientRect().top)).toBe(headerTop);
    const firstSelection = block.getByRole("button", { name: "항목 8", exact: true });
    const secondSelection = page.getByRole("button", { name: "항목 9", exact: true });
    await firstSelection.tap();
    await secondSelection.tap();
    const selection = page.getByRole("group", { name: "블록 선택 작업" });
    await expect(selection.getByRole("status")).toHaveText("블록 2개 선택");
    const top = () => block.evaluate(element => element.getBoundingClientRect().top);
    const original = await top();
    const ask = selection.getByRole("button", { name: "질문하기" });
    await expect(ask).toBeInViewport({ ratio: 1 });
    await ask.tap();
    const question = page.getByRole("textbox", { name: "새 블록 추가 또는 질문" });
    await expect(question).toBeFocused();
    await expect(page.getByRole("list", { name: "참조 블록" }).getByRole("listitem")).toHaveText(["항목 8", "항목 9"]);
    await question.fill("이 수치의 기준일은?");
    await page.getByRole("button", { name: "읽던 블록으로 돌아가기" }).click();
    await expect(page.getByRole("article", { name: "항목 9", exact: true })).toBeFocused();
    await expect.poll(async () => Math.abs(await top() - original)).toBeLessThanOrEqual(2);
    await secondSelection.tap();
    await expect(selection.getByRole("status")).toHaveText("블록 1개 선택");
    await selection.getByRole("button", { name: "전체 해제" }).tap();
    await expect(selection).toHaveCount(0);
    await expect(firstSelection).toHaveAttribute("aria-pressed", "false");
    await expect(secondSelection).toHaveAttribute("aria-pressed", "false");
    const navigation = page.getByRole("navigation", { name: "작업 영역 전환" });
    await navigation.getByRole("button", { name: "대화", exact: true }).tap();
    await expect(question).toHaveValue("이 수치의 기준일은?");
    await expect(page.getByRole("list", { name: "참조 블록" })).toHaveCount(0);
  });
});

test("applies the current ticker while the previous search result is still recent", async ({ page }) => {
  const fixture = await openDraft(page);
  await page.route("**/api/fastapi-langgraph/research-canvas/data/symbols?*", route => {
    const query = new URL(route.request().url()).searchParams.get("q");
    return route.fulfill({ json: query === "Apple" ? [{ ticker: "AAPL", name: "Apple Inc." }] : [] });
  });
  await page.getByRole("button", { name: "연결 종목 AAPL" }).click();
  const input = page.getByRole("combobox", { name: "연결 종목", exact: true });
  await input.fill("Apple");
  await expect(page.locator('datalist option[value="AAPL"]')).toHaveCount(1);
  await input.fill("NVDA");
  await input.press("Enter");
  await expect(page.getByRole("button", { name: "연결 종목 NVDA" })).toBeEnabled();
  expect(fixture.writes).toHaveLength(1);
  expect(fixture.writes[0].changes).toEqual({ state: { $ticker: "NVDA" } });
});

test("leaves a slow shared canvas without showing its late error in the workspace", async ({ page }) => {
  const shareId = "ui-polish-missing";
  const { promise: release, resolve } = Promise.withResolvers<void>();
  const { promise: responded, resolve: respond } = Promise.withResolvers<void>();
  await page.route(`**/api/research-canvas/shares/${shareId}`, async route => {
    await release;
    try { await route.fulfill({ status: 404, json: { detail: "공유 캔버스 오류" } }); }
    finally { respond(); }
  });
  await page.route("**/api/research-canvas/shares?*", route => route.fulfill({ json: { items: [] } }));
  await page.goto(`/research-canvas?share=${shareId}`);
  await expect(page.getByText("공유 캔버스를 여는 중…")).toBeVisible();
  const nav = page.getByRole("navigation", { name: "리서치 캔버스 메뉴" });
  try {
    await nav.getByRole("button", { name: "라이브러리" }).click();
    await expect(nav.getByRole("button", { name: "라이브러리" })).toHaveAttribute("aria-current", "page");
  } finally {
    resolve();
  }
  await responded;
  await expect(page.getByText("아직 공개된 캔버스가 없습니다.")).toBeVisible();
  await expect(page.getByText("공유 캔버스 오류")).toHaveCount(0);
  await nav.getByRole("button", { name: "내 캔버스" }).click();
  await expect(nav.getByRole("button", { name: "내 캔버스" })).toHaveAttribute("aria-current", "page");
  await expect(page).not.toHaveURL(/share=/);
});

test("checks share titles and lets users copy the address manually if clipboard access fails", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: async () => { throw new DOMException("Clipboard denied", "NotAllowedError"); } },
    });
  });
  await openDraft(page, "리서치 분석 ".repeat(20));
  const publishedTitles: string[] = [];
  await page.route("**/api/research-canvas/shares", async route => {
    if (route.request().method() !== "POST") return route.fallback();
    publishedTitles.push(route.request().postDataJSON().title);
    await route.fulfill({ json: { id: "ui-polish-demo", ownerToken: "test-only" } });
  });
  await page.getByRole("button", { name: "고정본 발행", exact: true }).click({ timeout: 5000 });
  const title = page.getByRole("textbox", { name: "제목" });
  const publish = page.getByRole("button", { name: "발행", exact: true });
  await expect.poll(async () => (await title.inputValue()).length).toBe(120);
  await title.fill("   ");
  await expect(publish).toBeDisabled();
  await title.fill("  분기 실적 요약  ");
  await publish.click();

  const link = page.getByRole("textbox", { name: "공유 링크" });
  await expect(link).toBeVisible();
  await page.getByRole("button", { name: "링크 복사" }).click();
  await expect(page.getByRole("status").filter({ hasText: "공유 링크를 복사하지 못했습니다." })).toBeVisible();
  await expect(link).toBeFocused();
  await expect.poll(() => link.evaluate(input => (input as HTMLInputElement).selectionEnd))
    .toBe((await link.inputValue()).length);
  expect(publishedTitles).toEqual(["분기 실적 요약"]);
});

for (const width of [1440, 390]) {
  test(`sidebar canvas link returns to the start screen at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    const fixture = await openDraft(page);
    const workspace = page.getByRole("region", { name: "분석 캔버스", exact: true });
    await expect(workspace.getByRole("button", { name: "캔버스 작업" })).toBeEnabled();
    if (width < 768) await page.getByRole("button", { name: "Toggle Sidebar", exact: true }).click();
    const link = page.getByRole("link", { name: "리서치 캔버스", exact: true });
    await link.click();
    await expect(page).toHaveURL(/\/research-canvas$/);
    await expect(page.getByRole("heading", { name: "분석을 한 캔버스에서." })).toBeVisible();
    await expect(workspace).toHaveCount(0);
    await expect(page.getByRole("dialog", { name: "Sidebar" })).toHaveCount(0);
    await page.getByRole("combobox", { name: "저장된 캔버스" }).selectOption("ui-polish");
    await expect(workspace).toBeVisible();
    expect(fixture.writes).toHaveLength(0);
  });
}
