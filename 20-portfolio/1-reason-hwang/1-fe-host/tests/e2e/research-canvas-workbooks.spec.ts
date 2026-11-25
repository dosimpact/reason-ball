import { expect, test, type Page } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import path from "node:path";

test.skip(process.env.CANVAS_LIVE_WORKBOOKS !== "1", "Requires running graph and live public data providers.");
test.setTimeout(150_000);
test.use({ viewport: { width: 1580, height: 960 } });

// Each test has a fresh page and only deletes threads used by its generation requests.
const ownedThreads = new WeakMap<Page, Set<string>>();
test.beforeEach(async ({ page }) => {
  const ids = new Set<string>();
  ownedThreads.set(page, ids);
  page.on("request", request => {
    const route = new URL(request.url()).pathname.match(/^\/api\/fastapi-langgraph\/threads\/([a-f0-9-]+)\/runs\/stream$/);
    if (request.method() === "POST" && route) ids.add(route[1]);
  });
});
test.afterEach(async ({ page, request }) => {
  for (const id of ownedThreads.get(page) ?? []) {
    const response = await request.delete("/api/fastapi-langgraph/threads/" + id);
    expect([200, 204, 404]).toContain(response.status());
  }
});

async function openWorkbook(page: Page, name: string) {
  await page.goto("/research-canvas");
  await page.getByRole("region", { name: "주제별 캔버스" }).getByRole("button", { name: new RegExp(name) }).click();
  await expect(page.getByRole("log")).toContainText("캔버스를 구성했습니다", { timeout: 100_000 });
  return page.getByRole("region", { name: "분석 캔버스" });
}
async function capture(page: Page, name: string) {
  const dir = process.env.CANVAS_SCREENSHOT_DIR;
  if (dir) {
    await mkdir(dir, { recursive: true });
    await page.screenshot({ path: path.join(dir, name + ".png"), animations: "disabled" });
  }
}
async function choose(page: Page, label: string, option: string) {
  await page.getByRole("combobox", { name: label, exact: true }).click();
  await page.getByRole("option", { name: option, exact: true }).click();
}

test("volume-weighted levels respond to symbol, horizon and overlay selection", async ({ page }) => {
  const region = await openWorkbook(page, "거래량 가중");
  const chart = region.locator(".iui-financial-plot, article:has(canvas)").last();
  await expect(region.getByRole("cell", { name: /^(지지|저항)$/ }).first()).toBeVisible();
  const priceCanvas = region.getByTestId("financial-chart-canvas");
  await priceCanvas.scrollIntoViewIfNeeded();
  await priceCanvas.hover({ position: { x: 250, y: 160 } });
  await expect(region.getByRole("tooltip")).toContainText("거래량");
  await capture(page, "support");
  await region.getByRole("button", { name: "1년", exact: true }).click();
  await expect(region.getByText(/005930.KS · 1wk/).first()).toBeVisible();
  await choose(page, "가격 표시", "종가선");
  await choose(page, "가격 축", "로그");
  await expect(region.getByRole("figure", { name: /line chart/ })).toBeVisible();
  await choose(page, "가격 표시", "캔들");
  await choose(page, "가격 축", "선형");
  await region.locator("summary").filter({ hasText: "가격대별 이익배수" }).click();
  await region.getByRole("textbox", { name: "주당순이익" }).fill("10000");
  await region.getByRole("button", { name: "현재 종목에 EPS 적용" }).click();
  await expect(region.getByRole("columnheader", { name: "PER (배)" })).toBeVisible();
  await capture(page, "support-valuation");
  await choose(page, "지지·저항 구간", "숨김");
  await choose(page, "지지·저항 구간", "표시");
  await region.getByLabel("종목 선택", { exact: true }).fill("NVDA");
  await region.getByRole("button", { name: /NVDA · NVIDIA/i }).first().click();
  await expect(region.getByText(/NVDA · 1wk/).first()).toBeVisible();
  await expect(region.getByRole("columnheader", { name: "PER (배)" })).toHaveCount(0);
  await chart.scrollIntoViewIfNeeded();
  await capture(page, "support-nvda");
});

test("COMEX metals switch across four weekly reports and can refresh", async ({ page }) => {
  const region = await openWorkbook(page, "CFTC");
  const table = region.getByRole("table");
  await expect(table.getByRole("row")).toHaveCount(6);
  const gold = await table.innerText();
  await region.getByRole("button", { name: "은", exact: true }).click();
  await expect.poll(() => table.innerText()).not.toBe(gold);
  await region.getByRole("button", { name: "구리", exact: true }).click();
  await expect(region.getByRole("button", { name: "구리", exact: true })).toHaveAttribute("aria-pressed", "true");
  const refreshed = page.waitForResponse(response => response.url().includes("/data/positions?metal=copper") && response.ok());
  await region.getByRole("button", { name: "데이터 새로고침" }).click();
  await refreshed;
  await expect(table.getByRole("columnheader")).toHaveCount(6);
  await region.getByRole("img").first().scrollIntoViewIfNeeded();
  await capture(page, "positions-copper");
});

test("cycle assessment appears on the monthly chart and survives reopening", async ({ page }) => {
  const region = await openWorkbook(page, "경기순환");
  await expect(region.locator("canvas").first()).toBeVisible();
  await region.getByText("최근 관측 지수", { exact: true }).scrollIntoViewIfNeeded();
  await capture(page, "cycle");
  for (const label of ["주문·수요", "신용 여건", "고용"]) await choose(page, label, "개선");
  await region.getByRole("button", { name: "이 달의 평가 저장" }).click();
  const table = region.getByRole("table").last();
  await expect(table.getByRole("row")).toHaveCount(2);
  await expect(table.getByRole("cell", { name: "3", exact: true })).toBeVisible();
  await page.reload();
  await expect(table.getByRole("cell", { name: "3", exact: true })).toBeVisible();
  await choose(page, "신용 여건", "악화");
  await region.getByRole("button", { name: "이 달의 평가 저장" }).click();
  await expect(table.getByRole("row")).toHaveCount(2);
  await expect(table.getByRole("cell", { name: "2", exact: true })).toBeVisible();
  await capture(page, "cycle-saved");
});

test("KOSPI refresh updates the shared annual table and ranking", async ({ page }) => {
  const region = await openWorkbook(page, "코스피");
  const allYears = region.getByRole("table").first();
  const ranking = region.getByRole("table").nth(1);
  await expect(allYears.getByRole("row").nth(1)).toContainText("1990");
  await expect(ranking.getByRole("row")).toHaveCount(11);
  const refreshed = page.waitForResponse(response => response.url().includes("/data/kospi-mdd") && response.ok());
  await region.getByRole("button", { name: "데이터 새로고침" }).click();
  const { asOf } = await (await refreshed).json();
  await expect(region.getByText(asOf, { exact: true }).first()).toBeVisible();
  await capture(page, "mdd-coverage");
  await allYears.locator("thead").scrollIntoViewIfNeeded();
  await capture(page, "mdd");
});

test("global liquidity dashboard relates policy, funding, assets, breadth and BIS credit", async ({ page }) => {
  const region = await openWorkbook(page, "글로벌 유동성");
  await expect(region.getByText("순유동성 주간 변화 기여도 (13주)", { exact: true }).last()).toBeVisible();
  await expect(region.getByText(/BIS 미국 외 비은행 차입자에 대한 USD 신용 잔액/).last()).toBeVisible();
  await expect(region.locator("svg[role=img]").first()).toBeVisible();
  await expect(region.getByRole("table").first()).toBeVisible();
});

test("global liquidity dashboard opens when the client omits extended chart support", async ({ page }) => {
  await page.route("**/threads/*/runs/stream", async route => {
    const body = route.request().postDataJSON();
    expect(body.input.supportsExtendedCharts).toBe(true);
    delete body.input.supportsExtendedCharts;
    await route.continue({ postData: JSON.stringify(body) });
  });
  const region = await openWorkbook(page, "글로벌 유동성");
  await expect(region.getByText(/^막대 = Δ연준 총자산/).last()).toBeVisible();
  await expect(region.getByText(/BIS 미국 외 비은행 차입자에 대한 USD 신용 잔액/).last()).toBeVisible();
});

test("oil learning map includes pipeline routes, tanker classes and evidence", async ({ page }) => {
  const region = await openWorkbook(page, "석유 산업 학습 지도");
  await expect(region.getByText("LR2", { exact: true })).toBeVisible();
  const pipeline = region.locator("details").filter({ has: page.getByRole("link", { name: /PHMSA/, includeHidden: true }) }).first();
  await pipeline.locator("summary").click();
  await expect(pipeline.getByRole("link", { name: /PHMSA/ })).toBeVisible();
});

test("quality investing and Tiger Cub views accompany a dated Fundsmith filing", async ({ page }) => {
  const region = await openWorkbook(page, "Tiger Cub");
  await region.getByRole("button", { name: "Tiger Cub", exact: true }).click();
  await expect(region.getByRole("cell", { name: "Tiger Global", exact: true })).toBeVisible();
  await expect(region.getByText("54.5%", { exact: true })).toBeVisible();
  await expect(region.getByText("WAT", { exact: true }).last()).toBeVisible();
});
