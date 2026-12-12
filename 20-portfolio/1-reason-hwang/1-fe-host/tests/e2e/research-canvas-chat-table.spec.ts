import { expect, test, type Locator } from "./fixtures/canvas-session";
import { mockCanvasDrafts } from "./fixtures/research-canvas-drafts";

function renderedLines(locator: Locator) {
  return locator.evaluate(element => {
    const range = document.createRange();
    range.selectNodeContents(element);
    return range.getClientRects().length;
  });
}

test("a narrow canvas chat scrolls its table while keeping dates and years readable", async ({ page }) => {
  const threadId = "drawdown-table";
  const explanation = "장중 고가에서 이후 거래일의 장중 저가까지 비교한 하락률입니다. ".repeat(4).trim();
  const answer = [
    "코스피의 연간 최대낙폭을 비교했습니다.",
    "",
    "| 순위 | 연도 | 고점 날짜 · 지수 | 저점 날짜 · 지수 | 낙폭률 |",
    "| --- | --- | --- | --- | --- |",
    "| 1 | 1997 | 1997-06-18 · 799.54 | 1997-12-13 · 338.94 | -57.61% |",
    "",
    "| 해석 |",
    "| --- |",
    `| ${explanation} |`,
  ].join("\n");
  await mockCanvasDrafts(page, { initial: {
    threadId, id: "kospi", title: "코스피 연간 최대낙폭", blocks: [],
    conversation: [{ question: "코스피 연간 최대낙폭을 비교해 줘.", answer, status: "complete" }],
  } });
  await page.route("**/api/fastapi-langgraph/threads/*", route => route.fulfill({ json: { status: "idle" } }));
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`/research-canvas?thread=${threadId}`);
  const log = page.getByRole("log", { name: "질문 및 답변" });
  const year = log.getByRole("cell", { name: "1997", exact: true });
  await expect(year).toBeVisible();
  expect(await renderedLines(year)).toBe(1);
  expect(await renderedLines(log.getByRole("cell", { name: "1997-06-18 · 799.54" }))).toBe(1);
  expect(await renderedLines(log.getByRole("cell", { name: explanation }))).toBeGreaterThan(1);
  expect(await log.evaluate(element => element.scrollWidth <= element.clientWidth + 1)).toBe(true);
  const viewport = log.locator(".iui-table-scroll").first();
  const scrolled = await viewport.evaluate(element => {
    element.scrollLeft = element.scrollWidth;
    return element.scrollLeft;
  });
  expect(scrolled).toBeGreaterThan(0);
  await expect(log.getByRole("cell", { name: "-57.61%" })).toBeInViewport();
});
