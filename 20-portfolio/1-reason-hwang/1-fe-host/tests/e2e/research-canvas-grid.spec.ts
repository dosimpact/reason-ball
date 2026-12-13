import { expect, test, type Locator, type Page } from "./fixtures/canvas-session";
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
    state: { $researchCanvasColumns: 2 },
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
    stored: (declaration: string) => fixture.drafts.get(document.threadId)?.document.blocks.find(block => block.declaration === declaration),
  };
}

async function drag(page: Page, handle: Locator, target: Locator, position: "before" | "after", {
  cancel = false,
  inspect,
}: { cancel?: boolean; inspect?: (pointer: { x: number; y: number }) => Promise<void> } = {}) {
  await handle.scrollIntoViewIfNeeded();
  const point = await handle.boundingBox();
  if (!point) throw new Error("The grid handle must be visible");
  const x = point.x + point.width / 2;
  const y = point.y + point.height / 2;
  const targetBox = await bounds(target);
  const pointer = { x: targetBox.x + targetBox.width / 2, y: targetBox.y + (position === "before" ? 5 : targetBox.height - 5) };
  await page.mouse.move(x, y);
  await page.mouse.down();
  try {
    await page.mouse.move(pointer.x, pointer.y, { steps: 8 });
    await inspect?.(pointer);
    if (cancel) await page.keyboard.press("Escape");
  } finally {
    await page.mouse.up();
  }
}

async function bounds(locator: Locator) {
  await locator.waitFor({ state: "visible" });
  const box = await locator.boundingBox();
  if (!box) throw new Error("The grid panel must be visible");
  return box;
}

const gapError = (top: { y: number; height: number }, bottom: { y: number }) =>
  Math.abs(bottom.y - top.y - top.height - 12);

test("uses one column and natural heights for every group in an older two-column draft", async ({ page }) => {
  const { region, actions } = await openGrid(page, gridProgram, 2400);
  const article = (name: string) => region.getByRole("article", { name, exact: true });
  const analysis = article("분석");
  const first = article("첫 근거");
  const second = article("둘째 근거");
  const third = article("셋째 근거");
  const notes = article("메모");
  await expect(page.getByLabel("그리드 템플릿", { exact: true })).toHaveCount(0);

  async function expectSingleColumn() {
    await expect.poll(async () => {
      const [a, b, c] = await Promise.all([bounds(first), bounds(second), bounds(third)]);
      return Math.max(Math.abs(a.x - b.x), Math.abs(b.x - c.x), gapError(a, b), gapError(b, c));
    }).toBeLessThanOrEqual(1);
    await expect.poll(async () => gapError(await bounds(analysis), await bounds(notes))).toBeLessThanOrEqual(1);
  }

  await expectSingleColumn();
  const toolbar = second.getByRole("group", { name: "둘째 근거 블록 도구" });
  const parentToolbar = analysis.getByRole("group", { name: "분석 블록 도구", exact: true });
  const card = second.locator(":scope > .research-canvas-block-content > [data-slot=card]");
  const resting = await bounds(card);
  await expect(toolbar).toHaveCSS("pointer-events", "none");
  await second.hover();
  const hoverColor = await second.evaluate(node => getComputedStyle(node).borderTopColor);
  await expect(second).toHaveCSS("outline-style", "none");
  await expect(toolbar).toHaveCSS("opacity", "1");
  await expect(parentToolbar).toHaveCSS("opacity", "0");
  await toolbar.hover();
  expect(await bounds(card)).toEqual(resting);
  await second.getByText("거래량 추이").click();
  await expect(second).toHaveAttribute("data-selected", "true");
  await expect(second).toHaveCSS("border-color", "rgb(37, 99, 235)");
  await expect(second).toHaveCSS("outline-style", "none");
  await notes.hover();
  await expect(notes).toHaveCSS("border-top-color", hoverColor);
  expect(hoverColor).not.toBe("rgb(37, 99, 235)");
  await expect(second).toHaveCSS("border-color", "rgb(37, 99, 235)");
  await expect(toolbar).toHaveCSS("opacity", "0");
  expect(await bounds(card)).toEqual(resting);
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

  await page.reload();
  await expect(actions).toBeEnabled();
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
      return Math.max(...boxes.slice(1).map((box, i) => gapError(boxes[i], box)));
    }).toBeLessThanOrEqual(1);
  }

  await expectOrder(first, second, third);
  await drag(page, secondHandle, first, "before", {
    inspect: async pointer => {
      await expect.poll(async () => {
        const moving = await bounds(secondHandle);
        return Math.hypot(moving.x + moving.width / 2 - pointer.x, moving.y + moving.height / 2 - pointer.y);
      }).toBeLessThan(5);
      await expect(first).toHaveAttribute("data-drop-position", "before");
      await expect(page.getByRole("status", { name: "드롭 위치", exact: true })).toHaveText("첫 근거 앞으로 이동");
      await expect(page.locator(".research-canvas-drop-preview")).toHaveAttribute("data-drop-preview", "before");
      expect(fixture.writes).toHaveLength(0);
    },
  });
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
  await drag(page, secondHandle, third, "after", { cancel: true });
  await expectOrder(second, first, third);
  expect(fixture.writes).toHaveLength(beforeCancel);

  await first.hover();
  await first.getByRole("button", { name: "고정", exact: true }).click();
  await expect.poll(() => stored("first")?.pinned).toBe(true);
  await expect(actions).toBeEnabled();
  await expect(firstHandle).toBeDisabled();
  const beforePinDrag = fixture.writes.length;
  await drag(page, firstHandle, second, "before");
  await expectOrder(second, first, third);
  expect(fixture.writes).toHaveLength(beforePinDrag);

  const thirdHandle = third.getByRole("button", { name: "셋째 근거 이동", exact: true });
  await drag(page, thirdHandle, second, "before");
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

test("keeps authored OpenUI Grid boundary groups in the same full-width column", async ({ page }) => {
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
  await expect.poll(async () => gapError(await bounds(left), await bounds(right))).toBeLessThanOrEqual(1);
  await expect.poll(async () => (await bounds(grid)).width / (await bounds(region)).width).toBeGreaterThan(0.85);
  await expect.poll(async () => {
    const [a, b] = await Promise.all([bounds(left), bounds(right)]);
    return Math.max(Math.abs(a.x - b.x), Math.abs(a.width - b.width));
  }).toBeLessThan(2);
});

test("selects sibling references, displays the source link, and freezes controls during a draft save", async ({ page }) => {
  const { region, actions } = await openGrid(page);
  const article = (title: string) => region.getByRole("article", { name: title, exact: true });
  async function select(title: string, modifiers: ("Control" | "Shift")[] = []) {
    await article(title).hover();
    await article(title).getByRole("button", { name: title, exact: true }).click({ modifiers });
  }
  await select("첫 근거");
  await select("둘째 근거", ["Control"]);
  await expect(article("첫 근거")).toHaveAttribute("data-selected", "true");
  await expect(article("둘째 근거")).toHaveAttribute("data-selected", "true");
  await select("첫 근거");
  await select("셋째 근거", ["Shift"]);
  for (const title of ["첫 근거", "둘째 근거", "셋째 근거"]) {
    await expect(article(title)).toHaveAttribute("data-selected", "true");
  }

  const first = article("첫 근거");
  await expect(first.getByText("데이터 근거", { exact: true })).toHaveCount(0);
  await expect(first.getByRole("link", { name: "공개 데이터" })).toHaveAttribute("href", "https://example.com/data");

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
  } finally {
    resolve();
  }
  await expect(actions).toBeEnabled();
  await expect(first.getByRole("button", { name: "첫 근거 이동", exact: true })).toBeEnabled();
});

test("keeps chart editing controls on hover and updates RSI without rerunning the shared query", async ({ page }) => {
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
  const toolbar = panel.getByRole("group", { name: "가격 차트 블록 도구" });
  for (const name of ["가격 차트 이동", "고정", "가격 차트 삭제"]) {
    await expect(toolbar.getByRole("button", { name, exact: true })).toBeVisible();
  }
  await expect(panel.getByRole("button", { name: "가격 차트", exact: true })).toBeVisible();
  await expect(panel.getByRole("button", { name: /전체화면/ })).toHaveCount(0);
  await expect(chart).toBeVisible();
  await expect(region.getByText("NVDA RSI (15봉)", { exact: true })).toBeVisible();
  expect(requests).toHaveLength(1);
});

test("keeps sibling editor state and undo across Escape and the next drop", async ({ page }) => {
  const program = [
    "root = Col([first, second, third, memo])",
    'first = Card([Title("첫 근거"), Text("첫 값")])',
    'second = Card([Title("둘째 근거"), Text("둘째 값")])',
    'third = Card([Title("셋째 근거"), Text("셋째 값")])',
    'memo = RichTextEditor($memo, "편집기 기록")',
    '$memo = {"type":"doc","content":[{"type":"paragraph","content":[{"type":"text","text":"초기 메모"}]}]}',
  ].join("\n");
  const { region, actions, fixture } = await openGrid(page, program);
  const article = (name: string) => region.getByRole("article", { name, exact: true });
  const handle = article("첫 근거").getByRole("button", { name: "첫 근거 이동", exact: true });
  const editor = region.getByRole("textbox", { name: "편집기 기록", exact: true });
  await editor.fill("수정된 메모");
  await expect.poll(() => fixture.writes.length).toBeGreaterThan(0);
  await expect(actions).toBeEnabled();
  const before = fixture.writes.length;

  await drag(page, handle, article("셋째 근거"), "after", { cancel: true, inspect: async () => {
    await expect(region.getByRole("status", { name: "드롭 위치", exact: true })).toHaveText("셋째 근거 뒤로 이동");
  } });
  await expect(region.getByRole("status", { name: "드롭 위치", exact: true })).toHaveCount(0);
  await expect(editor).toHaveText("수정된 메모");
  expect(fixture.writes).toHaveLength(before);
  expect((await bounds(article("첫 근거"))).y).toBeLessThan((await bounds(article("셋째 근거"))).y);

  await drag(page, handle, article("셋째 근거"), "after");
  await expect.poll(() => fixture.writes.length).toBe(before + 1);
  await expect(actions).toBeEnabled();
  await expect(editor).toHaveText("수정된 메모");
  await expect.poll(async () => (await bounds(article("첫 근거"))).y > (await bounds(article("셋째 근거"))).y).toBe(true);

  await editor.press(process.platform === "darwin" ? "Meta+z" : "Control+z");
  await expect(editor).toHaveText("초기 메모");
});

test("uses visible order for Alt and preserves a pinned slot on a root-bottom drop", async ({ page }) => {
  const program = [
    "root = Col([first, second, third])",
    'first = Card([Title("첫 근거"), Text("첫 값")])',
    'second = Card([Title("둘째 근거"), Text("둘째 값")])',
    'third = Card([Title("셋째 근거"), Text("셋째 값")])',
  ].join("\n");
  const { region, actions, fixture, stored } = await openGrid(page, program);
  const article = (name: string) => region.getByRole("article", { name, exact: true });
  const first = article("첫 근거");
  const handle = first.getByRole("button", { name: "첫 근거 이동", exact: true });
  const second = article("둘째 근거");
  const third = article("셋째 근거");
  await expect.poll(async () => gapError(await bounds(second), await bounds(third))).toBeLessThanOrEqual(1);
  await drag(page, handle, third, "after", { inspect: async () => {
    await expect(third).toHaveAttribute("data-drop-position", "after");
  } });
  await expect.poll(() => [stored("second")?.layout.y, stored("third")?.layout.y, stored("first")?.layout.y]).toEqual([0, 4, 8]);
  await expect(actions).toBeEnabled();

  await handle.press("Alt+ArrowUp");
  await expect.poll(() => [stored("second")?.layout.y, stored("first")?.layout.y, stored("third")?.layout.y]).toEqual([0, 4, 8]);
  await expect(actions).toBeEnabled();
  await expect(handle).toBeFocused();
  expect(fixture.writes).toHaveLength(2);

  await third.hover();
  await third.getByRole("button", { name: "고정", exact: true }).click();
  await expect.poll(() => stored("third")?.pinned).toBe(true);
  await expect(actions).toBeEnabled();
  const secondHandle = second.getByRole("button", { name: "둘째 근거 이동", exact: true });
  const from = await bounds(secondHandle);
  const x = from.x + from.width / 2;
  const y = from.y + from.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  try {
    await page.mouse.move(x + 12, y + 5);
    const rootDrop = region.locator("[data-canvas-root-drop]");
    const bottom = await bounds(rootDrop);
    await page.mouse.move(bottom.x + bottom.width / 2, bottom.y + bottom.height / 2, { steps: 8 });
    await expect(rootDrop).toHaveAttribute("data-drop-position", "after");
  } finally {
    await page.mouse.up();
  }
  await expect.poll(() => [stored("first")?.layout.y, stored("second")?.layout.y, stored("third")?.layout.y]).toEqual([0, 4, 8]);
  expect(stored("third")?.pinned).toBe(true);
  expect(fixture.writes).toHaveLength(4);
});

test("copies the entire OpenUI Lang program even with one block selected", async ({ page }) => {
  await page.addInitScript(() => Object.defineProperty(navigator, "clipboard", {
    value: { writeText: async (text: string) => { sessionStorage.setItem("copied-program", text); } },
  }));
  const { actions, region } = await openGrid(page);
  const first = region.getByRole("article", { name: "첫 근거", exact: true });
  await first.hover();
  await first.getByRole("button", { name: "첫 근거", exact: true }).click();
  await expect(first).toHaveAttribute("data-selected", "true");
  await actions.click();
  await page.getByRole("menuitem", { name: "전체 OpenUI Lang 복사" }).click();
  await expect(page.getByText("캔버스 전체 OpenUI Lang을 복사했습니다.")).toBeVisible();
  expect(await page.evaluate(() => sessionStorage.getItem("copied-program"))).toBe(gridProgram);
});

test("offers manual OpenUI Lang copying when clipboard access fails", async ({ page }) => {
  await page.addInitScript(() => Object.defineProperty(navigator, "clipboard", {
    value: { writeText: async () => { throw new Error("Permission denied"); } },
  }));
  const { actions } = await openGrid(page);
  await actions.click();
  await page.getByRole("menuitem", { name: "전체 OpenUI Lang 복사" }).click();
  const source = page.getByRole("textbox", { name: "캔버스 전체 OpenUI Lang" });
  await expect(source).toHaveValue(gridProgram);
  await expect(source).toBeFocused();
  await expect.poll(() => source.evaluate((node: HTMLTextAreaElement) => node.selectionEnd - node.selectionStart)).toBe(gridProgram.length);
  await page.keyboard.press("Escape");
  await expect(source).toHaveCount(0);
});
