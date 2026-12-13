import { expect, test, type Locator, type Page } from "./fixtures/canvas-session";
import { indexCanvasProgram } from "../../src/_pages/research-canvas/model/canvas-program";
import { mockCanvasDrafts } from "./fixtures/research-canvas-drafts";

const program = [
  "root = Col([moving, source, destination])",
  'moving = Card([Title("이동 카드"), plot])',
  'plot = Chart("line", prices.bars, "time", ["close"])',
  'source = Card([Title("왼쪽 그룹"), left])',
  'left = Col([Title("왼쪽 내부"), Text("왼쪽 그룹의 검토 항목"), peer])',
  'peer = Chart("bar", prices.bars, "time", ["volume"])',
  'destination = Card([Title("오른쪽 그룹"), right])',
  'right = Col([Title("오른쪽 내부"), Text("오른쪽 그룹의 검토 항목"), note])',
  'note = Card([Title("기존 메모"), Slider($period, 12, 24, 1, "조회 기간")])',
  "$period = 16",
  'prices = Query("technical_analysis_chart", {ticker:"NVDA",count:$period,interval:"1d"}, {bars:[],status:"loading"})',
].join("\n");
const draft = {
  ...indexCanvasProgram({ ticker: "NVDA", blocks: [] }, program),
  id: "nested-pointer-drag", threadId: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
  title: "그룹 이동 검증", conversation: [],
};

async function box(locator: Locator) {
  await expect(locator).toBeVisible();
  const result = await locator.boundingBox();
  if (!result) throw new Error("Expected a visible drag element");
  return result;
}

async function pickUp(page: Page, handle: Locator) {
  await handle.scrollIntoViewIfNeeded();
  const from = await box(handle);
  const x = from.x + from.width / 2;
  const y = from.y + from.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 12, y + 5, { steps: 3 });
}

async function holdOver(page: Page, target: Locator, position: "inside" | "after") {
  const to = await box(target);
  const y = position === "inside" ? Math.min(53, to.height / 2) : to.height - 5;
  await page.mouse.move(to.x + to.width / 2, to.y + y, { steps: 12 });
}

test("moves a live subtree between root and nested groups with visible drop cues and one save per drop", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 2350 });
  const fixture = await mockCanvasDrafts(page, { initial: draft });
  const requests: string[] = [];
  await page.route(`**/api/fastapi-langgraph/threads/${draft.threadId}`, route => route.fulfill({ json: { status: "idle" } }));
  await page.route("**/api/fastapi-langgraph/technical-analysis/chart?**", route => {
    const count = new URL(route.request().url()).searchParams.get("count")!;
    requests.push(count);
    return route.fulfill({ json: { symbol: "NVDA", bars: Array.from({ length: Number(count) }, (_, index) => ({
      time: `2026-01-${String(index + 1).padStart(2, "0")}`,
      open: 99 + index, high: 102 + index, low: 98 + index, close: 100 + index, volume: 1000 + index,
    })) } });
  });
  await page.goto(`/research-canvas?thread=${draft.threadId}`);
  const workspace = page.getByRole("region", { name: "분석 캔버스", exact: true });
  const block = (name: string) => draft.blocks.find(item => item.declaration === name)!;
  const article = (name: string) => workspace.locator(`article[data-canvas-block="${block(name).id}"]`);
  const moving = article("moving");
  const handle = moving.getByRole("button", { name: "이동 카드 이동", exact: true });
  const actions = workspace.getByRole("button", { name: "캔버스 작업", exact: true });
  const status = page.getByRole("status", { name: "드롭 위치", exact: true });
  const preview = page.locator(".research-canvas-drop-preview");
  const rootDrop = workspace.locator("[data-canvas-root-drop]");
  const stored = () => fixture.drafts.get(draft.threadId)!.document;

  async function expectParent(parent?: string) {
    if (parent) await expect(moving).toHaveAttribute("data-parent-id", block(parent).id);
    else await expect(moving).not.toHaveAttribute("data-parent-id");
    await expect(article("plot")).toHaveAttribute("data-parent-id", block("moving").id);
    await expect(actions).toBeEnabled();
    expect(stored().blocks.find(item => item.id === block("moving").id)?.parentId).toBe(parent ? block(parent).id : undefined);
  }

  async function dropInside(target: "left" | "right", label: string) {
    const before = fixture.writes.length;
    await pickUp(page, handle);
    try {
      await holdOver(page, article(target), "inside");
      await expect(moving).toHaveAttribute("data-canvas-dragging", "true");
      await expect(article(target)).toHaveAttribute("data-drop-position", "inside");
      await expect(status).toHaveText(`${label} 안으로 이동`);
      await expect(preview).toHaveAttribute("data-drop-preview", "inside");
      await expect(preview).toHaveCSS("outline-style", "solid");
      await expect(article(target)).toHaveCSS("outline-style", "none");
      await expect(article(target)).toHaveCSS("border-color", "rgba(0, 0, 0, 0)");
      await expect(preview).toHaveCSS("border-radius", await article(target).evaluate(node => getComputedStyle(node).borderRadius));
      expect(fixture.writes).toHaveLength(before);
    } finally {
      await page.mouse.up();
    }
    await expectParent(target);
    await expect(preview).toHaveCount(0);
    expect(fixture.writes).toHaveLength(before + 1);
  }

  await expect(article("plot").getByRole("img", { name: /line chart/ })).toBeVisible();
  await expect(article("peer").getByRole("img", { name: /bar chart/ })).toBeVisible();
  expect(requests).toEqual(["16"]);
  await workspace.getByRole("slider", { name: "조회 기간", exact: true }).press("ArrowRight");
  await expect.poll(() => stored().state?.$period).toBe(17);
  await expect(actions).toBeEnabled();
  await expect.poll(() => [...requests]).toEqual(["16", "17"]);

  await dropInside("left", "왼쪽 내부");
  await dropInside("right", "오른쪽 내부");
  const beforeRootDrop = fixture.writes.length;
  await pickUp(page, handle);
  try {
    await expect(rootDrop).toHaveText("캔버스 맨 아래로 이동");
    const target = await box(rootDrop);
    await page.mouse.move(target.x + target.width / 2, target.y + target.height / 2, { steps: 12 });
    await expect(rootDrop).toHaveAttribute("data-drop-position", "after");
    await expect(status).toHaveText("캔버스 맨 아래로 이동");
    await expect(preview).toHaveAttribute("data-drop-preview", "after");
    expect(fixture.writes).toHaveLength(beforeRootDrop);
  } finally {
    await page.mouse.up();
  }
  await expectParent();
  const rootOrder = () => workspace.locator("article[data-canvas-block]:not([data-parent-id])").evaluateAll(
    articles => articles.map(article => article.getAttribute("data-canvas-block")),
  );
  const finalRootOrder = ["source", "destination", "moving"].map(name => block(name).id);
  await expect.poll(rootOrder).toEqual(finalRootOrder);
  expect(fixture.writes).toHaveLength(beforeRootDrop + 1);

  await actions.click();
  await page.getByRole("menuitem", { name: "되돌리기", exact: true }).click();
  await expectParent("right");
  await actions.click();
  await page.getByRole("menuitem", { name: "다시 실행", exact: true }).click();
  await expectParent();
  await expect(article("plot").getByRole("img", { name: /line chart/ })).toBeVisible();
  expect(requests).toEqual(["16", "17"]);
  expect(stored().blocks.map(item => item.id).sort()).toEqual(draft.blocks.map(item => item.id).sort());

  await page.reload();
  await expectParent();
  await expect.poll(rootOrder).toEqual(finalRootOrder);
  await expect(workspace.getByRole("slider", { name: "조회 기간", exact: true })).toHaveAttribute("aria-valuenow", "17");
  await expect(article("plot").getByRole("img", { name: /line chart/ })).toBeVisible();
  await expect(article("peer").getByRole("img", { name: /bar chart/ })).toBeVisible();
  expect(requests).toEqual(["16", "17", "17"]);
});

test("places a nested block at the visible root insertion when dropping on blank canvas", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 2350 });
  const fixture = await mockCanvasDrafts(page, { initial: draft });
  await page.route(`**/api/fastapi-langgraph/threads/${draft.threadId}`, route => route.fulfill({ json: { status: "idle" } }));
  await page.route("**/api/fastapi-langgraph/technical-analysis/chart?**", route => route.fulfill({ json: { symbol: "NVDA", bars: [] } }));
  await page.goto(`/research-canvas?thread=${draft.threadId}`);
  const workspace = page.getByRole("region", { name: "분석 캔버스", exact: true });
  const actions = workspace.getByRole("button", { name: "캔버스 작업", exact: true });
  const status = page.getByRole("status", { name: "드롭 위치", exact: true });
  const rootBlocks = workspace.locator("article[data-canvas-block]:not([data-parent-id])");
  const block = (name: string) => draft.blocks.find(item => item.declaration === name)!;
  const article = (name: string) => workspace.locator(`article[data-canvas-block="${block(name).id}"]`);
  const peer = article("peer");
  const handle = peer.getByRole("button", { name: / 이동$/ });
  await expect(actions).toBeEnabled();

  async function drop(x: number, y: number, label: string, order: string[]) {
    const before = fixture.writes.length;
    await pickUp(page, handle);
    try {
      await page.mouse.move(x, y, { steps: 12 });
      await expect(status).toHaveText(label);
      expect(fixture.writes).toHaveLength(before);
    } finally {
      await page.mouse.up();
    }
    await expect(actions).toBeEnabled();
    await expect(peer).not.toHaveAttribute("data-parent-id");
    await expect.poll(() => rootBlocks.evaluateAll(nodes => nodes.map(node => node.getAttribute("data-canvas-block"))))
      .toEqual(order.map(name => block(name).id));
    expect(fixture.drafts.get(draft.threadId)!.document.blocks.find(item => item.id === block("peer").id)?.parentId).toBeUndefined();
    expect(fixture.writes).toHaveLength(before + 1);
  }

  const first = await box(article("moving"));
  await drop(first.x + first.width / 2, first.y - 8, "이동 카드 앞으로 이동", ["peer", "moving", "source", "destination"]);

  const moving = await box(article("moving"));
  const source = await box(article("source"));
  await drop(moving.x + moving.width / 2, (moving.y + moving.height + source.y) / 2,
    "왼쪽 그룹 앞으로 이동", ["moving", "peer", "source", "destination"]);

  const destination = await box(article("destination"));
  await drop(destination.x - 8, destination.y + destination.height * .75,
    "캔버스 맨 아래로 이동", ["moving", "source", "destination", "peer"]);
});

test("cancels Escape, outside and descendant drops without changing the draft", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 2350 });
  const fixture = await mockCanvasDrafts(page, { initial: draft });
  await page.route(`**/api/fastapi-langgraph/threads/${draft.threadId}`, route => route.fulfill({ json: { status: "idle" } }));
  await page.route("**/api/fastapi-langgraph/technical-analysis/chart?**", route => route.fulfill({ json: { symbol: "NVDA", bars: [] } }));
  await page.goto(`/research-canvas?thread=${draft.threadId}`);
  const workspace = page.getByRole("region", { name: "분석 캔버스", exact: true });
  const moving = workspace.getByRole("article", { name: "이동 카드", exact: true });
  const handle = moving.getByRole("button", { name: "이동 카드 이동", exact: true });
  const chapter = workspace.getByRole("article", { name: "오른쪽 내부", exact: true });
  const note = workspace.getByRole("article", { name: "기존 메모", exact: true });
  const preview = page.locator(".research-canvas-drop-preview");
  const actions = workspace.getByRole("button", { name: "캔버스 작업", exact: true });
  await expect(actions).toBeEnabled();
  const before = fixture.writes.length;

  await pickUp(page, handle);
  try {
    await holdOver(page, note, "after");
    await expect(note).toHaveAttribute("data-drop-position", "after");
    await expect(preview).toHaveAttribute("data-drop-preview", "after");
    await expect(page.getByRole("status", { name: "드롭 위치" })).toHaveText("기존 메모 뒤로 이동");
    expect(fixture.writes).toHaveLength(before);
    await page.keyboard.press("Escape");
  } finally {
    await page.mouse.up();
  }
  await expect(preview).toHaveCount(0);
  expect(fixture.writes).toHaveLength(before);

  const descendant = moving.getByRole("article", { name: "차트", exact: true });
  const child = await box(descendant);
  await pickUp(page, handle);
  try {
    await page.mouse.move(child.x + child.width / 2, child.y + child.height / 2, { steps: 10 });
    await expect(preview).toHaveCount(0);
  } finally {
    await page.mouse.up();
  }
  await expect(moving).not.toHaveAttribute("data-parent-id");
  expect(fixture.writes).toHaveLength(before);

  await pickUp(page, handle);
  try {
    await holdOver(page, chapter, "inside");
    await expect(preview).toHaveAttribute("data-drop-preview", "inside");
    await page.mouse.move(12, 12, { steps: 10 });
    await expect(preview).toHaveCount(0);
  } finally {
    await page.mouse.up();
  }
  await expect(moving).not.toHaveAttribute("data-parent-id");
  expect(fixture.writes).toHaveLength(before);
  expect(fixture.drafts.get(draft.threadId)?.document.program).toBe(draft.program);

  await moving.hover();
  await moving.getByRole("group", { name: "이동 카드 블록 도구", exact: true })
    .getByRole("button", { name: "고정", exact: true }).click();
  await expect(handle).toBeDisabled();
  await expect(actions).toBeEnabled();
  await pickUp(page, handle);
  try {
    await holdOver(page, chapter, "inside");
    await expect(preview).toHaveCount(0);
  } finally {
    await page.mouse.up();
  }
  expect(fixture.writes).toHaveLength(before + 1);
});

test("directional drops persist a row, stack a column and collapse both on removal", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1100 });
  const initial = { ...draft, ...indexCanvasProgram({ ticker: "", blocks: [] }, [
    "root = Col([first, second, third])",
    'first = Card([Title("첫 번째 메모"), Text("첫 번째 분석 메모")])',
    'second = Card([Title("두 번째 메모"), Text("두 번째 분석 메모")])',
    'third = Card([Title("세 번째 메모"), Text("세 번째 분석 메모")])',
  ].join("\n")) };
  const fixture = await mockCanvasDrafts(page, { initial });
  await page.goto(`/research-canvas?thread=${initial.threadId}`);
  const notes = initial.blocks.map(({ id }) => page.locator(`article[data-canvas-block="${id}"]`));
  const [first, second, third] = notes;
  const saved = () => fixture.drafts.get(initial.threadId)!.document;
  const actions = page.getByRole("button", { name: "캔버스 작업", exact: true });
  async function drop(index: number, side: "right" | "above") {
    const before = fixture.writes.length;
    await notes[index].hover();
    await pickUp(page, notes[index].getByRole("button", { name: / 이동$/ }));
    try {
      const target = await box(first);
      const right = side === "right";
      await page.mouse.move(target.x + (right ? target.width - 9 : target.width / 2),
        target.y + (right ? target.height / 2 : 5), { steps: 12 });
      await expect(page.locator(".research-canvas-drop-preview")).toHaveText(
        right ? "첫 번째 메모 오른쪽으로 이동" : "첫 번째 메모 위로 이동");
      expect(fixture.writes).toHaveLength(before);
    } finally {
      await page.mouse.up();
    }
    await expect.poll(() => fixture.writes.length).toBe(before + 1);
    await expect(actions).toBeEnabled();
  }

  await drop(1, "right");
  await expect.poll(async () => (await box(second)).x - (await box(first)).x).toBeGreaterThan(200);
  await drop(2, "above");
  await page.reload();
  await expect.poll(async () => (await box(first)).y - (await box(third)).y).toBeGreaterThan(30);
  expect((await box(second)).x).toBeGreaterThan((await box(first)).x);
  expect(saved().blocks).toHaveLength(5);
  for (const [note, count] of [[third, 3], [second, 1]] as const) {
    await note.hover();
    await note.getByRole("button", { name: / 삭제$/ }).click();
    await expect.poll(() => saved().blocks.length).toBe(count);
    await expect(actions).toBeEnabled();
  }
  expect(saved().blocks[0].id).toBe(initial.blocks[0].id);
  expect(saved().program).not.toContain("_canvas_auto_");
  await page.reload();
  await expect(first).toBeVisible();
  await expect(first).not.toHaveAttribute("data-parent-id");
});
