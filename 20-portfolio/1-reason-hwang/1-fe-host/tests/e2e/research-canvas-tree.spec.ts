import { expect, test } from "@playwright/test";
import { mockCanvasDrafts } from "./fixtures/research-canvas-drafts";
import { indexCanvasProgram } from "../../src/_pages/research-canvas/model/canvas-program";
import { canvasQueryKey } from "../../src/_pages/research-canvas/model/research-canvas";

const program = [
  "root = Col([settings, analysis, destination])",
  'settings = Card([Title("조회 설정"), Slider($period, 20, 30, 1, "조회 기간"), Slider($rsiPeriod, 5, 20, 1, "RSI 기간")])',
  'analysis = Card([Title("시장 분석"), price, rsi])',
  "price = FinancialChart(prices)",
  "rsi = ResearchCanvasRsi(prices, $rsiPeriod)",
  'destination = Card([Title("별도 검토")])',
  '$ticker = "NVDA"',
  "$period = 24",
  "$rsiPeriod = 14",
  'prices = Query("technical_analysis_chart", {ticker:$ticker,count:$period,interval:"1d"}, {bars:[],status:"loading"})',
].join("\n");
const canvas = {
  ...indexCanvasProgram({ ticker: "NVDA", blocks: [] }, program),
  id: "research-tree", title: "가격과 RSI", conversation: [],
};

function marketData(symbol: string, count: number) {
  const bars = Array.from({ length: count }, (_, index) => {
    const close = 90 + index + ((index % 3) - 1) * 4;
    return {
      time: new Date(Date.UTC(2026, 0, index + 1)).toISOString().slice(0, 10),
      open: close - 0.5, high: close + 1, low: close - 1, close, volume: 10_000 + index,
    };
  });
  return { symbol, bars };
}

test("nested handles move the intended subtree and price and RSI share one reactive query", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 2000 });
  const requests: string[] = [];
  await page.route("**/api/fastapi-langgraph/technical-analysis/chart?**", async route => {
    const { searchParams } = new URL(route.request().url());
    const symbol = searchParams.get("ticker")!;
    const count = Number(searchParams.get("count"));
    requests.push(`${symbol}:${count}`);
    await route.fulfill({ json: marketData(symbol, count) });
  });
  await page.route("**/api/fastapi-langgraph/research-canvas/data/symbols?**", route => route.fulfill({ json: [] }));
  await mockCanvasDrafts(page);
  await page.addInitScript(initial => {
    const key = "research-canvas-v1";
    if (!localStorage.getItem(key)) localStorage.setItem(key, JSON.stringify([initial]));
  }, canvas);
  await page.goto("/research-canvas?id=research-tree");

  const region = page.getByRole("region", { name: "분석 캔버스" });
  const [settings, parent, price, rsi, destination] = canvas.blocks;
  const article = (id: string) => region.locator(`article[data-canvas-block="${id}"]`);
  const priceFigure = (symbol: string) => region.getByRole("figure", { name: `${symbol} candlestick chart` });
  const rsiFigure = (symbol: string, period: number) => region.getByText(`${symbol} RSI (${period}봉)`, { exact: true });

  await expect(priceFigure("NVDA")).toBeVisible();
  await expect(rsiFigure("NVDA", 14)).toBeVisible();
  const runtime = region.locator(".research-canvas-runtime > div > [aria-busy]");
  await expect(runtime).toHaveAttribute("aria-busy", "false");
  expect(requests.filter(request => request === "NVDA:24")).toHaveLength(1);

  const saveLock = region.getByRole("button", { name: "캔버스 작업", exact: true });
  await expect(saveLock).toBeEnabled();
  await region.getByRole("slider", { name: "RSI 기간" }).press("ArrowRight");
  await expect(rsiFigure("NVDA", 15)).toBeVisible();
  await expect(priceFigure("NVDA")).toBeVisible();
  expect(requests).toEqual(["NVDA:24"]);

  await expect(saveLock).toBeEnabled();
  await region.getByRole("slider", { name: "조회 기간" }).press("ArrowRight");
  await expect.poll(() => requests.filter(request => request === "NVDA:25")).toHaveLength(1);
  const tickerButton = region.getByRole("button", { name: /^연결 종목(?: |$)/ });
  await expect(tickerButton).toHaveAccessibleName("연결 종목 NVDA");
  await expect(tickerButton).toBeEnabled();
  await tickerButton.press("Enter");
  const ticker = page.getByRole("dialog", { name: "연결 종목 설정" }).getByLabel("연결 종목", { exact: true });
  await expect(ticker).toBeFocused();
  await ticker.fill("AAPL");
  await page.getByRole("button", { name: "종목 적용", exact: true }).click();
  await expect(ticker).toBeHidden();
  await expect(tickerButton).toHaveAccessibleName("연결 종목 AAPL");
  await expect(priceFigure("AAPL")).toBeVisible();
  await expect(rsiFigure("AAPL", 15)).toBeVisible();
  expect(requests.filter(request => request === "AAPL:25")).toHaveLength(1);

  const plot = priceFigure("AAPL").getByTestId("financial-chart-canvas");
  await plot.hover({ position: { x: 180, y: 100 } });
  await expect(priceFigure("AAPL").getByRole("tooltip")).toContainText("종가");

  await region.getByRole("button", { name: rsi.title, exact: true }).click();
  const handle = region.getByRole("button", { name: `${rsi.title} 이동`, exact: true });
  await handle.press("Alt+ArrowLeft");
  await expect(article(rsi.id)).not.toHaveAttribute("data-parent-id");
  await expect(handle).toBeEnabled();
  await handle.press("Alt+ArrowDown");
  await expect(handle).toBeEnabled();
  await handle.press("Alt+ArrowRight");
  await expect(article(rsi.id)).toHaveAttribute("data-parent-id", destination.id);
  await expect(article(price.id)).toHaveAttribute("data-parent-id", parent.id);
  await expect(region.getByRole("button", { name: rsi.title, exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(rsiFigure("AAPL", 15)).toBeVisible();

  const parentHandle = region.getByRole("button", { name: `${parent.title} 이동`, exact: true });
  const rootOrder = () => region.locator("article[data-canvas-block]:not([data-parent-id])").evaluateAll(
    nodes => nodes.map(node => (node as HTMLElement).dataset.canvasBlock),
  );
  await expect(parentHandle).toBeEnabled();
  await parentHandle.press("Alt+ArrowUp");
  await expect.poll(rootOrder).toEqual([parent.id, settings.id, destination.id]);
  await expect(parentHandle).toBeEnabled();
  await parentHandle.press("Alt+ArrowDown");
  await expect.poll(rootOrder).toEqual([settings.id, parent.id, destination.id]);
  await expect(parentHandle).toBeFocused({ timeout: 3000 });
  await expect(article(price.id)).toHaveAttribute("data-parent-id", parent.id);
  await expect(article(rsi.id)).toHaveAttribute("data-parent-id", destination.id);
  await expect(rsiFigure("AAPL", 15)).toBeVisible();
  expect(requests).toEqual(["NVDA:24", "NVDA:25", "AAPL:25"]);
});


test("a published single-program canvas opens with its saved values and no live requests", async ({ page }) => {
  const id = "published-research-tree";
  const priceData = marketData("MSFT", 25);
  const key = canvasQueryKey("technical_analysis_chart", { ticker: "MSFT", count: 25, interval: "1d" });
  let requests = 0;
  await page.route("**/api/fastapi-langgraph/technical-analysis/chart?**", route => {
    requests++;
    return route.abort();
  });
  await page.route(`**/api/research-canvas/shares/${id}`, route => route.fulfill({ json: {
    id, title: canvas.title, topic: "차트", listed: true, imports: 0, updatedAt: "2026-11-25T01:00:00Z",
    snapshot: {
      ...canvas, ticker: "MSFT", state: { $ticker: "MSFT", $period: 25, $rsiPeriod: 11 },
      queryData: { [key]: priceData },
    },
  } }));
  await page.goto(`/research-canvas?share=${id}`);
  await expect(page.getByRole("figure", { name: "MSFT candlestick chart" })).toBeVisible();
  await expect(page.getByText("MSFT RSI (11봉)", { exact: true })).toBeVisible();
  await expect(page.getByRole("slider", { name: "RSI 기간" })).toBeDisabled();
  expect(requests).toBe(0);
});

test("a compact analysis group leaves both rate buttons available to the mouse", async ({ page }) => {
  const program = [
    'root = Col([panel])',
    'panel = Card([Title("미국 물가"), rates])',
    'rates = Col([SegmentedControl($mode, ["YoY", "MoM"]), Text($mode == "YoY" ? "3.84%" : "0.32%")])',
    '$mode = "YoY"',
  ].join("\n");
  const canvas = {
    ...indexCanvasProgram({ ticker: "", blocks: [] }, program),
    id: "rate-selector", title: "물가 비교", conversation: [],
  };
  await mockCanvasDrafts(page);
  await page.addInitScript(initial => {
    localStorage.setItem("research-canvas-v1", JSON.stringify([initial]));
  }, canvas);
  await page.goto("/research-canvas?id=rate-selector");
  const group = page.locator('.research-canvas-block[data-compact="true"]').filter({
    has: page.locator('[data-slot="toggle-group"]'),
  }).last();
  for (const [label, value] of [["MoM", "0.32%"], ["YoY", "3.84%"]]) {
    const button = group.getByText(label, { exact: true });
    await button.hover();
    await button.click();
    await expect(group.getByText(value, { exact: true })).toBeVisible();
  }
});

test("a compact action button remains clickable when its editing tools appear", async ({ page }) => {
  const program = [
    'root = Col([panel])',
    'panel = Card([Title("검토"), actions])',
    'actions = Col([IconButton("check", @Set($message, "갱신됨"), "표시 전환"), Text($message)])',
    '$message = "준비됨"',
  ].join("\n");
  const canvas = {
    ...indexCanvasProgram({ ticker: "", blocks: [] }, program),
    id: "compact-action", title: "검토 도구", conversation: [],
  };
  await mockCanvasDrafts(page);
  await page.addInitScript(initial => {
    localStorage.setItem("research-canvas-v1", JSON.stringify([initial]));
  }, canvas);
  await page.goto("/research-canvas?id=compact-action");
  const button = page.getByRole("button", { name: "표시 전환", exact: true });
  await button.hover();
  await button.click({ timeout: 3000 });
  await expect(page.getByText("갱신됨", { exact: true })).toBeVisible();
});
