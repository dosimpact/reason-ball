import { expect, test } from "@playwright/test";
import { mockCanvasDrafts } from "./fixtures/research-canvas-drafts";

test("a missing SEC source leaves the FRED block visible and can recover independently", async ({ page }) => {
  await mockCanvasDrafts(page);
  await page.route("**/api/fastapi-langgraph/threads/*", route => route.fulfill({ json: { status: "idle" } }));
  let secAvailable = false;
  let fredRequests = 0;
  let secRequests = 0;
  const initial = Promise.withResolvers<void>();
  await page.route("**/research-canvas/data/fred?series=UNRATE", route => {
    fredRequests++;
    return route.fulfill({ json: { source: "FRED", rows: [{ date: "2026-10-01", value: 4.2 }] } });
  });
  await page.route("**/research-canvas/data/sec?ticker=SNDK", async route => {
    secRequests++;
    if (secRequests === 1) await initial.promise;
    return secAvailable ? route.fulfill({ json: {
      source: "SEC EDGAR",
      rows: [{ metric: "revenue", label: "매출", periodEnd: "2026-09-30", filed: "2026-11-01", value: 120, unit: "USD", form: "10-Q", accession: "fixture" }],
    } }) : route.fulfill({ status: 404, json: { detail: "조회할 수 있는 공시 실적이 없습니다." } });
  });
  await page.addInitScript(() => {
    const program = [
      "root = Col([fundamentals, employment])",
      'sec = Query("research_canvas_sec", {ticker:"SNDK"}, {rows:[]})',
      'fred = Query("research_canvas_fred", {series:"UNRATE"}, {rows:[]})',
      'fundamentals = Card([Title("샌디스크 실적"), ResearchCanvasData("sec",sec),Button("데이터 새로고침",Action([@Run(sec)]))])',
      'employment = Card([Title("미국 실업률"), ResearchCanvasData("fred",fred)])',
    ].join("\n");
    const blocks = ["fundamentals", "employment"].map((declaration, index) => ({
      id: declaration, declaration, title: declaration, pinned: false, layout: { x: 0, y: index * 10, w: 24, h: 10 },
    }));
    localStorage.setItem("research-canvas-v1", JSON.stringify([{
      id: "source-failure", title: "독립 조회 검증", ticker: "", program, blocks, conversation: [],
    }]));
  });

  await page.goto("/research-canvas?id=source-failure");
  const region = page.getByRole("region", { name: "분석 캔버스" });
  const sec = region.locator('[data-canvas-block="fundamentals"]');
  const fred = region.locator('[data-canvas-block="employment"]');
  const status = region.getByRole("region", { name: "고정본 발행 및 PDF 준비 상태" });
  try {
    await expect(fred.getByRole("cell", { name: "4.2" })).toBeVisible();
    await expect(status).toContainText("조회 대기");
    await expect(status.getByRole("listitem")).toHaveCount(1);
  } finally {
    initial.resolve();
  }
  await expect(sec.getByRole("alert")).toHaveText("조회할 수 있는 공시 실적이 없습니다.");
  await expect(status.getByRole("listitem")).toContainText("샌디스크 실적 · 데이터 · 조회 실패");
  await expect(status).not.toContainText("미국 실업률");
  const menu = page.getByRole("button", { name: "캔버스 작업" });
  await expect(page.getByRole("button", { name: "고정본 발행", exact: true })).toBeDisabled();
  await menu.click();
  await expect(page.getByRole("menuitem", { name: "PDF / 인쇄" })).toBeDisabled();
  await page.keyboard.press("Escape");
  await status.getByRole("button", { name: "샌디스크 실적 · 데이터 패널로 이동" }).click();
  await expect(sec.getByRole("article", { name: "데이터", exact: true })).toBeFocused();
  await expect(fred.getByRole("cell", { name: "4.2" })).toBeVisible();
  expect(fredRequests).toBe(1);
  secAvailable = true;
  await sec.getByRole("button", { name: "조회 다시 시도" }).click();
  await expect(sec.getByRole("cell", { name: "매출", exact: true })).toBeVisible();
  await expect(sec.getByRole("alert")).toHaveCount(0);
  await expect(status).toBeHidden();
  await expect(page.getByRole("button", { name: "고정본 발행", exact: true })).toBeEnabled();
  await menu.click();
  await expect(page.getByRole("menuitem", { name: "PDF / 인쇄" })).toBeEnabled();
  expect(secRequests).toBe(2);
  expect(fredRequests).toBe(1);
});
