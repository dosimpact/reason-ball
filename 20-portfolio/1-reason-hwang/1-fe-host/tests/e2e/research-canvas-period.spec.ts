import { expect, test } from "@playwright/test";
import { indexCanvasProgram } from "../../src/_pages/research-canvas/model/canvas-program";
import type { Snapshot } from "../../src/_pages/research-canvas/model/research-canvas";
import { reloadAndOpenSavedCanvas, mockCanvasDrafts } from "./fixtures/research-canvas-drafts";

const program = [
  "root = Col([price, rsi, volume, independent])",
  "price = FinancialChartPlot(prices)",
  "rsi = ResearchCanvasRsi(prices, $rsiPeriod)",
  'volume = Chart("bar", prices.bars, "time", ["volume"])',
  'independent = Card([Title("독립 가격 차트"), Slider($peer_period, 6, 30, 1, "독립 조회 기간"), FinancialChartPlot(peer)])',
  '$ticker = "NVDA"',
  '$period = "24"',
  "$rsiPeriod = 14",
  "$peer_period = 20",
  'prices = Query("technical_analysis_chart", {interval:"1d",ticker:$ticker,count:$period}, {bars:[],status:"loading"})',
  'peer = Query("technical_analysis_chart", {ticker:"AAPL",count:$peer_period,interval:"1d"}, {bars:[],status:"loading"})',
].join("\n");
const threadId = "38dddedf-1d44-4740-a129-c1570abc7336";
const canvas = {
  ...indexCanvasProgram({ ticker: "NVDA", blocks: [] }, program),
  id: "period-canvas", threadId, title: "연결 가격 기간 비교", conversation: [],
};
const fetchedAt = "2026-12-01T08:00:00Z";
const asOf = "2026-11-30";

function marketData(symbol: string, interval: string, count: number) {
  const step = interval === "1wk" ? 7 : 1;
  const bars = Array.from({ length: count }, (_, index) => {
    const offset = count - index - 1;
    const close = 500 - offset;
    return {
      time: new Date(Date.UTC(2026, 10, 30 - offset * step)).toISOString().slice(0, 10),
      open: close - 1, high: close + 2, low: close - 2, close, volume: 100_000 - offset * 100,
    };
  });
  return { symbol, interval, bars, source: "Yahoo Finance", source_url: `https://finance.yahoo.com/quote/${symbol}/`, as_of: asOf, fetched_at: fetchedAt };
}

test("shared period, comparable observations, and connector evidence survive reopening and publication", async ({ page }) => {
  const { drafts } = await mockCanvasDrafts(page, { initial: canvas });
  const requests: string[] = [];
  await page.route("**/api/fastapi-langgraph/technical-analysis/chart?**", async route => {
    const { searchParams } = new URL(route.request().url());
    const symbol = searchParams.get("ticker")!;
    const interval = searchParams.get("interval")!;
    const count = Number(searchParams.get("count"));
    requests.push(`${symbol}:${interval}:${count}`);
    await route.fulfill({ json: marketData(symbol, interval, count === 126 ? 80 : count) });
  });

  let runs = 0;
  await page.route("**/runs/stream", async route => { runs++; await route.abort(); });

  await page.goto(`/research-canvas?thread=${threadId}`);
  const period = page.getByRole("combobox", { name: "공통 기간" });
  const compare = page.getByRole("checkbox", { name: "이전 기간 비교" });
  const comparison = page.getByRole("region", { name: "이전 기간 비교" });
  const price = page.getByRole("article", { name: "가격 차트", exact: true })
    .filter({ has: page.getByRole("figure", { name: "NVDA candlestick chart", exact: true }) });
  const evidence = price.getByText("데이터 근거", { exact: true });
  await expect(page.getByRole("figure", { name: "NVDA candlestick chart" })).toBeVisible();
  await expect(period).toHaveValue("panel");
  await expect(compare).toBeDisabled();
  await expect.poll(() => [...requests].sort()).toEqual(["AAPL:1d:20", "NVDA:1d:24"]);

  await period.selectOption("3m");
  await expect.poll(() => requests.includes("NVDA:1d:63")).toBe(true);
  await compare.click();
  await expect(comparison.getByRole("status")).toHaveText("같은 관측 기준으로 완료된 두 기간을 확인할 수 없습니다.");
  await expect(period).toBeEnabled();
  await period.selectOption("1y");
  await expect.poll(() => requests.includes("NVDA:1wk:52")).toBe(true);
  await expect(compare).toBeChecked();
  await expect(comparison.getByRole("rowheader", { name: "기간 말 RSI (14봉)" })).toBeVisible();
  await expect(comparison.getByRole("row", { name: /관측 구간/ })).toContainText("2025-12-08 ~ 2026-11-30");
  await expect(comparison.getByRole("row", { name: /관측 구간/ })).toContainText("2024-12-09 ~ 2025-12-01");
  await expect(comparison.getByRole("row", { name: /봉당 평균 거래량/ })).toContainText("97,450");
  expect(requests.filter(request => request === "NVDA:1wk:104")).toHaveLength(1);
  expect(requests.filter(request => request === "AAPL:1d:20")).toHaveLength(1);

  await expect(price.getByText(`기준일 ${asOf}`, { exact: true })).toBeVisible();
  await evidence.click();
  await expect(price.getByText("ticker = NVDA", { exact: true })).toBeVisible();
  await expect(price.getByText("interval = 1wk", { exact: true })).toBeVisible();
  await expect(price.getByText(fetchedAt, { exact: true })).toBeVisible();

  const localPeriod = page.getByRole("slider", { name: "독립 조회 기간" });
  await expect(localPeriod).toBeEnabled();
  await localPeriod.press("ArrowRight");
  await expect.poll(() => requests.includes("AAPL:1d:21")).toBe(true);
  await expect(period).toHaveValue("1y");
  await expect(compare).toBeChecked();
  await expect.poll(() => drafts.get(threadId)?.document.state?.$peer_period).toBe(21);
  expect(drafts.get(threadId)?.document.program).toBe(canvas.program);

  await reloadAndOpenSavedCanvas(page);
  await expect(period).toHaveValue("1y");
  await expect(compare).toBeChecked();
  await expect(comparison.getByRole("table")).toBeVisible();
  await expect(localPeriod).toHaveAttribute("aria-valuenow", "21");

  const shareId = "scope-comparison-fixture";
  let published: Snapshot | undefined;
  await page.route("**/api/research-canvas/shares", async route => {
    published = route.request().postDataJSON().snapshot;
    await route.fulfill({ json: { id: shareId, ownerToken: "test-fixture" } });
  });
  await page.route(`**/api/research-canvas/shares/${shareId}`, route => route.fulfill({ json: {
    id: shareId, title: canvas.title, topic: "", listed: true, updatedAt: fetchedAt, imports: 0, snapshot: published,
  } }));
  await page.getByRole("button", { name: "캔버스 작업" }).click();
  await page.getByRole("menuitem", { name: "공유", exact: true }).click();
  await page.getByRole("button", { name: "발행", exact: true }).click();
  await expect(page.getByRole("link", { name: "공유 캔버스 열기" })).toBeVisible();
  expect(Object.values(published?.queryData ?? {})).toContainEqual(expect.objectContaining({
    source: "Yahoo Finance",
    source_url: "https://finance.yahoo.com/quote/NVDA/",
    as_of: asOf,
    fetched_at: fetchedAt,
  }));
  const requestCount = requests.length;

  await page.goto(`/research-canvas?share=${shareId}`);
  await expect(comparison.getByRole("table")).toBeVisible();
  await expect(period).toBeHidden();
  await expect(price.getByText(`기준일 ${asOf}`, { exact: true })).toBeVisible();
  await evidence.click();
  await expect(price.getByText("ticker = NVDA", { exact: true })).toBeVisible();
  await expect(price.getByText("interval = 1wk", { exact: true })).toBeVisible();
  await expect(price.getByText(fetchedAt, { exact: true })).toBeVisible();
  await expect(price.locator("details").getByRole("link", { name: "Yahoo Finance" }))
    .toHaveAttribute("href", "https://finance.yahoo.com/quote/NVDA/");
  expect(requests).toHaveLength(requestCount);
  expect(runs).toBe(0);
});
