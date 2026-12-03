import { expect, test, type Locator, type Page } from "@playwright/test";
import { mockCanvasDrafts } from "./fixtures/research-canvas-drafts";
import { indexCanvasProgram } from "../../src/_pages/research-canvas/model/canvas-program";

const gridProgram = [
  "root = Col([analysis, notes])",
  'analysis = Card([Title("분석"), first, second, third])',
  'first = Card([Title("첫 근거"), Text("첫 값")])',
  'second = Card([Title("둘째 근거"), Text("거래량 추이"), Text("주가 변동"), Text("분기 공시"), Text("주요 위험"), Text("둘째 패널 마지막 내용")])',
  'third = Card([Title("셋째 근거"), Text("셋째 값")])',
  'notes = Card([Title("메모"), Text("검토 필요")])',
].join("\n");

async function openGrid(page: Page, program = gridProgram, width = 1600) {
  const snapshot = indexCanvasProgram({ ticker: "NVDA", blocks: [] }, program);
  const document = {
    ...snapshot, id: "grid-draft", threadId: "grid-draft-thread", title: "그리드 검증", conversation: [],
    blocks: snapshot.blocks.map(block => block.declaration === "first"
      ? { ...block, layout: { x: 0, y: 0, w: 10, h: 5 }, source: "공개 데이터", sourceUrl: "https://example.com/data" }
      : block),
  };
  const fixture = await mockCanvasDrafts(page, { initial: document });
  await page.route(`**/api/fastapi-langgraph/threads/${document.threadId}`, route => route.fulfill({ json: { status: "idle" } }));
  await page.setViewportSize({ width, height: 1150 });
  await page.goto(`/research-canvas?thread=${document.threadId}`);
  const region = page.getByRole("region", { name: "분석 캔버스" });
  const actions = region.getByRole("button", { name: "캔버스 작업", exact: true });
  await expect(actions).toBeEnabled();
  return {
    region, actions, fixture,
    savedDocument: () => fixture.drafts.get(document.threadId)?.document,
    stored: (declaration: string) => fixture.drafts.get(document.threadId)?.document.blocks.find(block => block.declaration === declaration),
  };
}

async function drag(page: Page, handle: Locator, dx: number, dy: number, cancel = false) {
  await handle.scrollIntoViewIfNeeded();
  const point = await handle.boundingBox();
  if (!point) throw new Error("The grid handle must be visible");
  const x = point.x + point.width / 2;
  const y = point.y + point.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + dx, y + dy, { steps: 8 });
  if (cancel) await page.keyboard.press("Escape");
  await page.mouse.up();
}

async function bounds(locator: Locator) {
  await locator.waitFor({ state: "visible" });
  const box = await locator.boundingBox();
  if (!box) throw new Error("The grid panel must be visible");
  return box;
}

const adjacent = (top: { y: number; height: number }, bottom: { y: number }) =>
  Math.abs(bottom.y - top.y - top.height);

test("uses natural panel heights and switches every group between one and two columns", async ({ page }) => {
  const { region, actions, savedDocument } = await openGrid(page, gridProgram, 2400);
  const article = (name: string) => region.getByRole("article", { name, exact: true });
  const analysis = article("분석");
  const first = article("첫 근거");
  const second = article("둘째 근거");
  const third = article("셋째 근거");
  const notes = article("메모");
  const template = page.getByLabel("그리드 템플릿", { exact: true });

  async function expectSingleColumn() {
    await expect.poll(async () => {
      const [a, b, c] = await Promise.all([bounds(first), bounds(second), bounds(third)]);
      return Math.max(Math.abs(a.x - b.x), Math.abs(b.x - c.x), adjacent(a, b), adjacent(b, c));
    }).toBeLessThan(2);
    await expect.poll(async () => adjacent(await bounds(analysis), await bounds(notes))).toBeLessThan(2);
  }

  async function expectTwoColumns() {
    await expect.poll(async () => {
      const [a, b, c] = await Promise.all([bounds(first), bounds(second), bounds(third)]);
      return Math.max(Math.abs(a.y - b.y), Math.abs(a.x + a.width - b.x), Math.abs(c.x - a.x), adjacent(a, c));
    }).toBeLessThan(2);
    await expect.poll(async () => {
      const [a, b] = await Promise.all([bounds(analysis), bounds(notes)]);
      return Math.max(Math.abs(a.y - b.y), Math.abs(a.x + a.width - b.x));
    }).toBeLessThan(2);
  }

  await expectSingleColumn();
  expect((await bounds(second)).height).toBeGreaterThan((await bounds(first)).height);
  await expect(region.getByRole("button", { name: /크기 조절/ })).toHaveCount(0);
  await expect(region.locator(".react-resizable-handle")).toHaveCount(0);
  const contents = region.locator(".research-canvas-block-content");
  await expect.poll(() => contents.evaluateAll(nodes => nodes.every(node =>
    node.scrollHeight <= node.clientHeight + 1
      && !["auto", "scroll", "hidden", "clip"].includes(getComputedStyle(node).overflowY),
  ))).toBe(true);
  const endOfContent = await bounds(second.getByText("둘째 패널 마지막 내용"));
  const secondPanel = await bounds(second);
  const endGap = secondPanel.y + secondPanel.height - endOfContent.y - endOfContent.height;
  expect(endGap).toBeGreaterThanOrEqual(-1);
  expect(endGap).toBeLessThan(32);

  await template.selectOption({ label: "1행 2개" });
  await expect.poll(() => savedDocument()?.state?.$researchCanvasColumns).toBe(2);
  await expect(actions).toBeEnabled();
  await expectTwoColumns();

  await page.reload();
  await expect(actions).toBeEnabled();
  await expectTwoColumns();
  await template.selectOption({ label: "1행 1개" });
  await expect.poll(() => savedDocument()?.state?.$researchCanvasColumns).toBe(1);
  await expectSingleColumn();
});

test("reorders and compacts nested panels, persists order, and keeps the pinned slot", async ({ page }) => {
  const { region, actions, fixture, stored } = await openGrid(page);
  const first = region.getByRole("article", { name: "첫 근거", exact: true });
  const second = region.getByRole("article", { name: "둘째 근거", exact: true });
  const third = region.getByRole("article", { name: "셋째 근거", exact: true });
  const firstHandle = first.getByRole("button", { name: "첫 근거 이동", exact: true });
  const secondHandle = second.getByRole("button", { name: "둘째 근거 이동", exact: true });

  async function expectOrder(...panels: Locator[]) {
    await expect.poll(async () => {
      const boxes = await Promise.all(panels.map(bounds));
      return Math.max(...boxes.slice(1).map((box, i) => adjacent(boxes[i], box)));
    }).toBeLessThan(2);
  }

  await expectOrder(first, second, third);
  await drag(page, secondHandle, 0, -(await bounds(first)).height);
  await expectOrder(second, first, third);
  await expect(actions).toBeEnabled();
  expect(fixture.writes).toHaveLength(1);
  expect(stored("second")?.parentId).toBe(stored("analysis")?.id);
  expect(stored("second")?.layout).toEqual({ x: 0, y: 0, w: 24, h: 4 });

  await actions.click();
  await page.getByRole("menuitem", { name: "되돌리기", exact: true }).click();
  await expectOrder(first, second, third);
  await expect(actions).toBeEnabled();
  await actions.click();
  await page.getByRole("menuitem", { name: "다시 실행", exact: true }).click();
  await expectOrder(second, first, third);
  await expect(actions).toBeEnabled();

  const beforeCancel = fixture.writes.length;
  await secondHandle.focus();
  await drag(page, secondHandle, 0, (await bounds(second)).height, true);
  await expectOrder(second, first, third);
  expect(fixture.writes).toHaveLength(beforeCancel);

  await first.hover();
  await first.getByRole("button", { name: "고정", exact: true }).click();
  await expect.poll(() => stored("first")?.pinned).toBe(true);
  await expect(actions).toBeEnabled();
  await expect(firstHandle).toBeDisabled();
  const beforePinDrag = fixture.writes.length;
  await drag(page, firstHandle, 0, -(await bounds(second)).height);
  await expectOrder(second, first, third);
  expect(fixture.writes).toHaveLength(beforePinDrag);

  const thirdHandle = third.getByRole("button", { name: "셋째 근거 이동", exact: true });
  await drag(page, thirdHandle, 0, -(await bounds(second)).height - (await bounds(first)).height);
  await expectOrder(third, first, second);
  await expect(actions).toBeEnabled();
  expect(fixture.writes).toHaveLength(beforePinDrag + 1);

  await page.reload();
  await expect(actions).toBeEnabled();
  await expectOrder(third, first, second);
  await expect(firstHandle).toBeDisabled();
  expect(stored("first")?.layout.y).toBe(4);
});

test("keeps keyboard focus through consecutive sibling moves and preserves independent grid groups", async ({ page }) => {
  const program = [
    'root = Col([first, second, third, Text("그리드 구분"), notes])',
    'first = Card([Title("첫 근거"), Text("첫 값")])',
    'second = Card([Title("둘째 근거"), Text("둘째 값")])',
    'third = Card([Title("셋째 근거"), Text("셋째 값")])',
    'notes = Card([Title("메모"), Text("별도 그리드")])',
  ].join("\n");
  const { region, actions, stored } = await openGrid(page, program);
  const first = region.getByRole("article", { name: "첫 근거", exact: true });
  const notes = region.getByRole("article", { name: "메모", exact: true });
  const move = first.getByRole("button", { name: "첫 근거 이동", exact: true });
  expect(stored("notes")?.layout.y).toBe(0);
  await expect(notes).toBeVisible();

  await move.focus();
  for (const y of [4, 8]) {
    await page.keyboard.press("ArrowDown");
    await expect.poll(() => stored("first")?.layout.y).toBe(y);
    await expect(actions).toBeEnabled();
    await expect(move).toBeFocused();
  }
  expect(stored("notes")?.layout.y).toBe(0);
});

test("applies the canvas template to authored OpenUI Grid boundary groups", async ({ page }) => {
  const program = [
    "root = Col([comparison])",
    "comparison = Grid([left, right], 2)",
    'left = Card([Title("왼쪽 패널"), Text("좌측 데이터")])',
    'right = Card([Title("오른쪽 패널"), Text("우측 데이터")])',
  ].join("\n");
  const { region } = await openGrid(page, program);
  const grid = region.getByRole("article", { name: "그리드", exact: true });
  const left = grid.getByRole("article", { name: "왼쪽 패널", exact: true });
  const right = grid.getByRole("article", { name: "오른쪽 패널", exact: true });
  await expect.poll(async () => adjacent(await bounds(left), await bounds(right))).toBeLessThan(2);
  await page.getByLabel("그리드 템플릿", { exact: true }).selectOption({ label: "1행 2개" });
  await expect.poll(async () => (await bounds(grid)).width / (await bounds(region)).width).toBeGreaterThan(0.85);
  await expect.poll(async () => {
    const [a, b] = await Promise.all([bounds(left), bounds(right)]);
    return Math.max(Math.abs(a.y - b.y), Math.abs(a.x + a.width - b.x));
  }).toBeLessThan(2);
});

test("selects sibling references, displays evidence, and freezes controls during a draft save", async ({ page }) => {
  const { region, actions } = await openGrid(page);
  const article = (title: string) => region.getByRole("article", { name: title, exact: true });
  const select = (title: string) => article(title).getByRole("button", { name: title, exact: true });
  await select("첫 근거").click();
  await select("둘째 근거").click({ modifiers: ["Control"] });
  await expect(article("첫 근거")).toHaveAttribute("data-selected", "true");
  await expect(article("둘째 근거")).toHaveAttribute("data-selected", "true");
  await select("첫 근거").click();
  await select("셋째 근거").click({ modifiers: ["Shift"] });
  for (const title of ["첫 근거", "둘째 근거", "셋째 근거"]) {
    await expect(article(title)).toHaveAttribute("data-selected", "true");
  }

  const first = article("첫 근거");
  await first.getByText("데이터 근거", { exact: true }).click();
  await expect(first.locator("details").getByRole("link", { name: "공개 데이터" })).toHaveAttribute("href", "https://example.com/data");

  const { promise: release, resolve } = Promise.withResolvers<void>();
  const { promise: arrived, resolve: receive } = Promise.withResolvers<void>();
  await page.route("**/api/fastapi-langgraph/research-canvas/drafts/grid-draft-thread", async route => {
    if (route.request().method() === "GET") return route.fallback();
    receive();
    await release;
    return route.fallback();
  });
  try {
    const notes = article("메모");
    await notes.hover();
    await notes.getByRole("button", { name: "고정", exact: true }).click();
    await arrived;
    await expect(actions).toBeDisabled();
    await expect(first.getByRole("button", { name: "첫 근거 이동", exact: true })).toBeDisabled();
    await expect(first.getByRole("button", { name: "첫 근거 전체화면으로 보기", exact: true })).toBeDisabled();
  } finally {
    resolve();
  }
  await expect(actions).toBeEnabled();
  await expect(first.getByRole("button", { name: "첫 근거 이동", exact: true })).toBeEnabled();
});

test("opens the existing chart fullscreen without rerunning its shared query or resetting state", async ({ page }) => {
  const program = [
    "root = Col([settings, price, rsi])",
    'settings = Card([Title("조회 설정"), Slider($period, 5, 20, 1, "RSI 기간")])',
    "price = FinancialChart(prices)",
    "rsi = ResearchCanvasRsi(prices, $period)",
    "$period = 14",
    'prices = Query("technical_analysis_chart", {ticker:"NVDA",count:24,interval:"1d"}, {bars:[],status:"loading"})',
  ].join("\n");
  const requests: string[] = [];
  await page.route("**/api/fastapi-langgraph/technical-analysis/chart?**", route => {
    requests.push(route.request().url());
    const bars = Array.from({ length: 24 }, (_, index) => ({
      time: new Date(Date.UTC(2026, 0, index + 1)).toISOString().slice(0, 10),
      open: 100 + index, high: 102 + index, low: 99 + index, close: 101 + index, volume: 10_000,
    }));
    return route.fulfill({ json: { symbol: "NVDA", bars } });
  });
  const { region, actions } = await openGrid(page, program);
  const panel = region.getByRole("article", { name: "가격 차트", exact: true });
  const chart = panel.getByRole("figure", { name: "NVDA candlestick chart" });
  await expect(chart).toBeVisible();
  await expect(region.getByText("NVDA RSI (14봉)", { exact: true })).toBeVisible();
  expect(requests).toHaveLength(1);
  await region.getByRole("slider", { name: "RSI 기간" }).press("ArrowRight");
  await expect(region.getByText("NVDA RSI (15봉)", { exact: true })).toBeVisible();
  await expect(actions).toBeEnabled();

  await panel.hover();
  await panel.getByRole("button", { name: "가격 차트 전체화면으로 보기", exact: true }).click();
  await expect.poll(() => panel.evaluate(element => document.fullscreenElement === element)).toBe(true);
  await expect(chart).toBeVisible();
  await panel.getByRole("button", { name: "가격 차트 전체화면 닫기", exact: true }).click();
  await expect.poll(() => page.evaluate(() => document.fullscreenElement === null)).toBe(true);
  await expect(chart).toBeVisible();
  await expect(region.getByText("NVDA RSI (15봉)", { exact: true })).toBeVisible();
  expect(requests).toHaveLength(1);
});
