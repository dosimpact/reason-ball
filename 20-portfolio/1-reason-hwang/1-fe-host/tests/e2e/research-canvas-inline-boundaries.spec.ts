import { expect, test, type Locator, type Page } from "@playwright/test";
import { processResearchCanvasDraft } from "../../src/_pages/research-canvas/model/draft-validation";
import { mockCanvasDrafts, openSavedCanvas } from "./fixtures/research-canvas-drafts";

const threadId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const draft = {
  id: "inline-boundaries", threadId, title: "표와 차트 작업본", ticker: "", conversation: [],
  program: [
    "root = Col([analysis])",
    'analysis = Card([Title("한 카드의 분석"), Table(["월", "값"], [["1월",10],["2월",12]]), Chart("line", [{month:"1월",value:10},{month:"2월",value:12}], "month")])',
  ].join("\n"),
  blocks: [{
    id: "existing-analysis", declaration: "analysis", title: "한 카드의 분석", pinned: false,
    layout: { x: 0, y: 0, w: 24, h: 4 },
  }],
};

async function box(panel: Locator) {
  await expect(panel).toBeVisible();
  const position = await panel.boundingBox();
  if (!position) throw new Error("The canvas block must have a bounding box");
  return position;
}

async function dragTo(page: Page, source: Locator, handle: Locator, target: Locator) {
  await handle.scrollIntoViewIfNeeded();
  const [origin, grip, destination] = await Promise.all([box(source), box(handle), box(target)]);
  const x = grip.x + grip.width / 2;
  const y = grip.y + grip.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  try {
    await page.mouse.move(x, y + destination.y - origin.y, { steps: 10 });
  } finally {
    await page.mouse.up();
  }
}

async function expectStack(first: Locator, second: Locator) {
  await expect.poll(async () => {
    const [above, below] = await Promise.all([box(first), box(second)]);
    return Math.max(Math.abs(below.y - above.y - above.height - 12), Math.abs(above.x - below.x));
  }).toBeLessThanOrEqual(1);
}

test("promotes and independently reorders a legacy Card's inline table and chart", async ({ page }) => {
  const fixture = await mockCanvasDrafts(page, { initial: draft });
  await page.setViewportSize({ width: 1440, height: 1200 });
  await page.goto(`/research-canvas?thread=${threadId}`);

  const region = page.getByRole("region", { name: "분석 캔버스", exact: true });
  const parent = region.getByRole("article", { name: "한 카드의 분석", exact: true });
  const table = parent.getByRole("article", { name: "표", exact: true });
  const chart = parent.getByRole("article", { name: "차트", exact: true });
  const tableHandle = table.getByRole("button", { name: "표 이동", exact: true });
  const chartHandle = chart.getByRole("button", { name: "차트 이동", exact: true });
  const actions = page.getByRole("button", { name: "캔버스 작업", exact: true });
  await expect(region.getByRole("article")).toHaveCount(3);
  await expect(parent.getByRole("button", { name: "한 카드의 분석 이동", exact: true })).toBeEnabled();
  await expect(tableHandle).toBeEnabled();
  await expect(chartHandle).toBeEnabled();
  await expect(table.getByRole("row")).toHaveCount(3);
  await expect(chart.getByRole("img", { name: /line chart/ })).toBeVisible();
  await expectStack(table, chart);
  await expect(actions).toBeEnabled();

  expect(fixture.writes).toHaveLength(1);
  expect(fixture.writes[0]).toMatchObject({ expectedRevision: 1, changes: { program: expect.any(String), blocks: expect.any(Array) } });
  const tableId = await table.getAttribute("data-canvas-block");
  const chartId = await chart.getAttribute("data-canvas-block");
  expect(tableId).toBeTruthy();
  expect(chartId).toBeTruthy();
  expect(chartId).not.toBe(tableId);
  await expect(table).toHaveAttribute("data-parent-id", draft.blocks[0].id);
  await expect(chart).toHaveAttribute("data-parent-id", draft.blocks[0].id);
  const stored = () => fixture.drafts.get(threadId)?.document.blocks;

  await dragTo(page, chart, chartHandle, table);
  await expectStack(chart, table);
  await expect.poll(() => stored()?.find(block => block.id === chartId)?.layout.y).toBe(0);
  await expect(actions).toBeEnabled();
  await dragTo(page, table, tableHandle, chart);
  await expectStack(table, chart);
  await expect.poll(() => stored()?.find(block => block.id === tableId)?.layout.y).toBe(0);
  await expect(actions).toBeEnabled();

  await actions.click();
  await page.getByRole("menuitem", { name: "되돌리기", exact: true }).click();
  await expectStack(chart, table);
  await expect(actions).toBeEnabled();
  await actions.click();
  await page.getByRole("menuitem", { name: "다시 실행", exact: true }).click();
  await expectStack(table, chart);
  await expect(actions).toBeEnabled();

  await table.hover();
  await table.getByRole("button", { name: "고정", exact: true }).click();
  await expect(tableHandle).toBeDisabled();
  await expect(actions).toBeEnabled();
  expect(stored()?.find(block => block.id === tableId)?.pinned).toBe(true);
  const writesBeforeReload = fixture.writes.length;
  const readsBeforeReload = fixture.reads.length;

  await page.reload();
  await expect(page).toHaveURL(/\/research-canvas$/);
  await expect(page.getByRole("heading", { name: "분석을 한 캔버스에서.", exact: true })).toBeVisible();
  expect(fixture.reads).toHaveLength(readsBeforeReload);
  await openSavedCanvas(page, draft.id);
  await expectStack(table, chart);
  await expect(actions).toBeEnabled();
  await expect(table).toHaveAttribute("data-canvas-block", tableId!);
  await expect(chart).toHaveAttribute("data-canvas-block", chartId!);
  await expect(tableHandle).toBeDisabled();
  expect(fixture.writes).toHaveLength(writesBeforeReload);

  await page.setViewportSize({ width: 390, height: 844 });
  await expectStack(table, chart);
  await expect(table.getByRole("table")).toBeVisible();
  await expect(chart.getByRole("img", { name: /line chart/ })).toBeVisible();
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(1);
});

test("opens the latest migrated draft when another tab wins the migration write", async ({ page }) => {
  const fixture = await mockCanvasDrafts(page, { initial: draft });
  const updatedTitle = "다른 탭에서 수정한 제목";
  const patchRevisions: number[] = [];
  await page.route(`**/api/fastapi-langgraph/threads/${threadId}`, route => route.fulfill({ json: { status: "idle" } }));
  await page.route(`**/api/fastapi-langgraph/research-canvas/drafts/${threadId}`, async route => {
    if (route.request().method() !== "PATCH") return route.fallback();
    patchRevisions.push(route.request().postDataJSON().expectedRevision);
    if (patchRevisions.length > 1) return route.fallback();
    fixture.drafts.set(threadId, {
      revision: 2,
      document: processResearchCanvasDraft({
        mode: "validate", document: { ...draft, title: updatedTitle },
      }),
    });
    return route.fulfill({ status: 409, json: { detail: "Research Canvas draft changed" } });
  });

  await page.goto(`/research-canvas?thread=${threadId}`);
  const region = page.getByRole("region", { name: "분석 캔버스", exact: true });
  await expect(region.getByRole("heading", { name: updatedTitle, exact: true })).toBeVisible();
  await expect(region.getByRole("article")).toHaveCount(3);
  const parent = region.getByRole("article", { name: "한 카드의 분석", exact: true });
  await expectStack(
    parent.getByRole("article", { name: "표", exact: true }),
    parent.getByRole("article", { name: "차트", exact: true }),
  );
  await expect(page.getByRole("button", { name: "캔버스 작업", exact: true })).toBeEnabled();
  expect(fixture.reads).toEqual([threadId, threadId]);
  expect(patchRevisions).toEqual([1]);
  expect(fixture.writes).toEqual([]);
  expect(fixture.drafts.get(threadId)?.revision).toBe(2);
});
