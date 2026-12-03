import { expect, test, type Locator, type Page } from "@playwright/test";
import { mockCanvasDrafts } from "./fixtures/research-canvas-drafts";
import { indexCanvasProgram } from "../../src/_pages/research-canvas/model/canvas-program";

const gridProgram = [
  "root = Col([analysis, notes])",
  'analysis = Card([Title("분석"), first, second, third])',
  'first = Card([Title("첫 근거"), Text("첫 값")])',
  'second = Card([Title("둘째 근거"), Text("둘째 값")])',
  'third = Card([Title("셋째 근거"), Text("셋째 값")])',
  'notes = Card([Title("메모"), Text("검토 필요")])',
].join("\n");

async function openGrid(page: Page, program = gridProgram) {
  const snapshot = indexCanvasProgram({ ticker: "NVDA", blocks: [] }, program);
  const document = {
    ...snapshot, id: "grid-draft", threadId: "grid-draft-thread", title: "그리드 검증", conversation: [],
    blocks: snapshot.blocks.map(block => block.declaration === "first"
      ? { ...block, layout: { x: 0, y: 0, w: 10, h: 5 }, source: "공개 데이터", sourceUrl: "https://example.com/data" }
      : block),
  };
  const fixture = await mockCanvasDrafts(page, { initial: document });
  await page.route(`**/api/fastapi-langgraph/threads/${document.threadId}`, route => route.fulfill({ json: { status: "idle" } }));
  await page.setViewportSize({ width: 1600, height: 1550 });
  await page.goto(`/research-canvas?thread=${document.threadId}`);
  const region = page.getByRole("region", { name: "분석 캔버스" });
  const actions = region.getByRole("button", { name: "캔버스 작업", exact: true });
  await expect(actions).toBeEnabled();
  return {
    region, actions, fixture,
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

test("resizes and moves a nested panel, then restores its saved geometry and pin", async ({ page }) => {
  const { region, actions, fixture, stored } = await openGrid(page);
  const first = region.getByRole("article", { name: "첫 근거", exact: true });
  const handle = first.getByRole("button", { name: "첫 근거 이동", exact: true });
  const resize = first.locator("..").locator(":scope > .react-resizable-handle-se");
  const original = stored("first")!.layout;

  await first.hover();
  await drag(page, resize, 90, 40);
  await expect.poll(() => stored("first")?.layout.w).toBeGreaterThan(original.w);
  const resized = stored("first")!.layout;
  expect(resized.h).toBe(original.h + 1);
  await expect(actions).toBeEnabled();
  await first.hover();
  await drag(page, handle, 90, 40);
  await expect.poll(() => stored("first")?.layout.x).toBeGreaterThan(resized.x);
  const moved = stored("first")!;
  expect(moved.layout.y).toBe(resized.y + 1);
  expect(moved.parentId).toBe(stored("analysis")?.id);
  expect(stored("analysis")?.layout).toEqual({ x: 0, y: 0, w: 24, h: 10 });
  await expect(actions).toBeEnabled();
  expect(fixture.writes).toHaveLength(2);

  await actions.click();
  await page.getByRole("menuitem", { name: "되돌리기", exact: true }).click();
  await expect.poll(() => stored("first")?.layout).toEqual(resized);
  await expect(actions).toBeEnabled();
  await actions.click();
  await page.getByRole("menuitem", { name: "다시 실행", exact: true }).click();
  await expect.poll(() => stored("first")?.layout).toEqual(moved.layout);
  await expect(actions).toBeEnabled();

  const writesBeforeCancel = fixture.writes.length;
  await first.hover();
  await handle.focus();
  await drag(page, handle, -90, -40, true);
  expect(fixture.writes).toHaveLength(writesBeforeCancel);
  expect(stored("first")?.layout).toEqual(moved.layout);

  const toolbar = first.getByRole("group", { name: "첫 근거 블록 도구", exact: true });
  await first.hover();
  await toolbar.getByRole("button", { name: "고정", exact: true }).click();
  await expect.poll(() => stored("first")?.pinned).toBe(true);
  await expect(actions).toBeEnabled();
  const saveCount = fixture.writes.length;
  await expect(handle).toBeDisabled();
  await expect(first.getByRole("button", { name: "첫 근거 크기 조절", exact: true })).toBeDisabled();
  const before = await first.boundingBox();
  if (await resize.isVisible()) await drag(page, resize, -90, -40);
  await drag(page, handle, -90, -40);
  expect(await first.boundingBox()).toEqual(before);
  expect(fixture.writes).toHaveLength(saveCount);

  await page.reload();
  await expect(first).toBeVisible();
  await expect(handle).toBeDisabled();
  await expect.poll(async () => {
    const reopened = await first.boundingBox();
    if (!before || !reopened) return Infinity;
    return Math.max(Math.abs(reopened.x - before.x), Math.abs(reopened.width - before.width), Math.abs(reopened.height - before.height));
  }).toBeLessThan(1);
  expect(stored("first")?.layout).toEqual(moved.layout);
});

test("pointer resize pushes movable siblings in one save and rejects a pinned collision", async ({ page }) => {
  const program = [
    "root = Col([first, second])",
    'first = Card([Title("첫 근거"), Text("첫 값")])',
    'second = Card([Title("둘째 근거"), Text("둘째 값")])',
  ].join("\n");
  const { region, actions, fixture, stored } = await openGrid(page, program);
  const first = region.getByRole("article", { name: "첫 근거", exact: true });
  const second = region.getByRole("article", { name: "둘째 근거", exact: true });
  const resize = first.locator("..").locator(":scope > .react-resizable-handle-se");
  const firstLayout = stored("first")!.layout;
  const secondLayout = stored("second")!.layout;

  await drag(page, resize, 0, 240);
  await expect.poll(() => stored("first")?.layout.h).toBe(firstLayout.h + 6);
  expect(stored("second")?.layout.y).toBe(firstLayout.y + firstLayout.h + 6);
  await expect.poll(async () => {
    const [top, bottom] = await Promise.all([first.boundingBox(), second.boundingBox()]);
    return top && bottom ? bottom.y - (top.y + top.height) : -1;
  }).toBeGreaterThanOrEqual(0);
  expect(fixture.writes).toHaveLength(1);
  await expect(actions).toBeEnabled();

  await actions.click();
  await page.getByRole("menuitem", { name: "되돌리기", exact: true }).click();
  await expect.poll(() => stored("first")?.layout).toEqual(firstLayout);
  expect(stored("second")?.layout).toEqual(secondLayout);
  await expect(actions).toBeEnabled();
  await second.hover();
  await second.getByRole("button", { name: "고정", exact: true }).click();
  await expect.poll(() => stored("second")?.pinned).toBe(true);
  await expect(actions).toBeEnabled();

  const writes = fixture.writes.length;
  const height = (await first.boundingBox())!.height;
  await drag(page, resize, 0, 240);
  await expect.poll(async () => (await first.boundingBox())?.height).toBeCloseTo(height, 0);
  expect(stored("first")?.layout).toEqual(firstLayout);
  expect(stored("second")?.layout).toEqual(secondLayout);
  expect(fixture.writes).toHaveLength(writes);
});

test("keeps separate grid groups at row zero and preserves focus through consecutive keyboard edits", async ({ page }) => {
  const program = [
    'root = Col([first, Text("그리드 구분"), notes])',
    'first = Card([Title("첫 근거"), Text("첫 값")])',
    'notes = Card([Title("메모"), Text("별도 그리드")])',
  ].join("\n");
  const { region, actions, stored } = await openGrid(page, program);
  const first = region.getByRole("article", { name: "첫 근거", exact: true });
  const notes = region.getByRole("article", { name: "메모", exact: true });
  const move = first.getByRole("button", { name: "첫 근거 이동", exact: true });
  const resize = first.getByRole("button", { name: "첫 근거 크기 조절", exact: true });
  expect(stored("first")?.layout.y).toBe(0);
  expect(stored("notes")?.layout.y).toBe(0);
  await expect(notes).toBeVisible();

  await move.focus();
  for (const x of [1, 2]) {
    await page.keyboard.press("ArrowRight");
    await expect.poll(() => stored("first")?.layout.x).toBe(x);
    await expect(actions).toBeEnabled();
    await expect(move).toBeFocused();
  }
  await resize.focus();
  for (const w of [11, 12]) {
    await page.keyboard.press("ArrowRight");
    await expect.poll(() => stored("first")?.layout.w).toBe(w);
    await expect(actions).toBeEnabled();
    await expect(resize).toBeFocused();
  }
  expect(stored("notes")?.layout.y).toBe(0);

  await page.reload();
  await expect(first).toBeVisible();
  await expect(notes).toBeVisible();
  expect(stored("first")?.layout).toEqual({ x: 2, y: 0, w: 12, h: 5 });
  expect(stored("notes")?.layout.y).toBe(0);
});

test("preserves the authored columns and full width of an OpenUI Grid", async ({ page }) => {
  const program = [
    "root = Col([comparison])",
    "comparison = Grid([left, right], 2)",
    'left = Card([Title("왼쪽 패널"), Text("좌측 데이터")])',
    'right = Card([Title("오른쪽 패널"), Text("우측 데이터")])',
  ].join("\n");
  const { region, stored } = await openGrid(page, program);
  const grid = region.getByRole("article", { name: "그리드", exact: true });
  const left = grid.getByRole("article", { name: "왼쪽 패널", exact: true });
  const right = grid.getByRole("article", { name: "오른쪽 패널", exact: true });
  await expect(left).toBeVisible();
  await expect(right).toBeVisible();
  expect(stored("left")?.layout).toEqual({ x: 0, y: 0, w: 12, h: 10 });
  expect(stored("right")?.layout).toEqual({ x: 12, y: 0, w: 12, h: 10 });
  await expect.poll(async () => {
    const [container, first, second] = await Promise.all([grid.boundingBox(), left.boundingBox(), right.boundingBox()]);
    return !!(container && first && second && Math.abs(first.y - second.y) < 1
      && second.x >= first.x + first.width && first.width + second.width > container.width * 0.8);
  }).toBe(true);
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
    await expect(first.getByRole("button", { name: "첫 근거 크기 조절", exact: true })).toBeDisabled();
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
