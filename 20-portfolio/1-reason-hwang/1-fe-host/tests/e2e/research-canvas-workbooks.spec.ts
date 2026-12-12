import { expect, test, type Page } from "./fixtures/canvas-session";
import { mkdir } from "node:fs/promises";
import path from "node:path";

test.skip(process.env.CANVAS_LIVE_WORKBOOKS !== "1", "Requires running graph and live public data providers.");
test.setTimeout(240_000);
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
test.afterEach(async ({ page }) => {
  for (const id of ownedThreads.get(page) ?? []) {
    const response = await page.request.delete("/api/fastapi-langgraph/threads/" + id);
    expect([200, 204, 404]).toContain(response.status());
  }
});

const topics = [
  ["글로벌 유동성", "liquidity"],
  ["거래량 가중", "support"],
  ["금·은·구리 CFTC", "positions"],
  ["석유 산업 학습 지도", "oil"],
  ["Tiger Cub와 퀄리티 투자", "tiger"],
  ["경기순환 체크리스트", "cycle"],
  ["코스피 연간 최대낙폭", "mdd"],
] as const;

for (const [name, screenshot] of topics) {
  test(`${name} generates an analysis canvas from its question`, async ({ page }) => {
    await page.goto("/research-canvas");
    await page.locator("summary").filter({ hasText: /^주제별 캔버스$/ }).click();
    const topic = page.getByRole("region", { name: "주제별 캔버스" });
    const stream = page.waitForResponse(response => response.request().method() === "POST" && response.url().endsWith("/runs/stream"));
    await topic.getByRole("button", { name: new RegExp(`^${name}`) }).click();
    await page.getByRole("button", { name: "캔버스 만들기", exact: true }).click();

    const events = await (await stream).text();
    expect(events).not.toContain("event: error");
    expect(events).toMatch(/"type"\s*:\s*"done"/);
    const canvas = page.getByRole("region", { name: "분석 캔버스" });
    await expect(canvas.locator("[data-canvas-block]").first()).toBeVisible();

    if (screenshot === "cycle") {
      await expect(canvas.getByRole("button", { name: "평가 저장", exact: true })).toBeVisible();
    }
    const dir = process.env.CANVAS_SCREENSHOT_DIR;
    if (dir) {
      await mkdir(dir, { recursive: true });
      await page.screenshot({ path: path.join(dir, screenshot + ".png"), animations: "disabled" });
    }
  });
}
