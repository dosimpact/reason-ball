import { expect, test } from "./fixtures/canvas-session";

test("shows progress while the first workspace is opening and preserves the question on failure", async ({ page }) => {
  const question = "NVDA 최근 3개월 주가와 RSI를 보여줘";
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/api/fastapi-langgraph/threads", async route => {
    await pending;
    await route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "서비스 연결 실패" }) });
  });
  await page.goto("/research-canvas");
  const input = page.getByRole("textbox", { name: "어떤 분석을 시작할까요?" });
  await input.fill(question);
  await page.getByRole("button", { name: "캔버스 만들기" }).click();
  try {
    await expect(page.getByRole("status").filter({ hasText: "캔버스를 준비하고 있습니다" })).toBeVisible();
    await expect(input).toBeDisabled();
  } finally {
    release();
  }
  await expect(input).toBeEnabled({ timeout: 45_000 });
  await expect(input).toHaveValue(question);
  await expect(page.getByRole("status").filter({ hasText: "캔버스를 준비하고 있습니다" })).toHaveCount(0);
});
