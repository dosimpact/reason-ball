import { expect, test } from "@playwright/test";

// Opt-in live SEC checks against the unified graph and an owned Host runtime.
const cases = [
  { name: "filing research", prompt: "저장된 AAPL 최신 10-K의 사업 개요와 핵심 위험 요인을 조사해 줘. SEC 10-K 원문 링크도 명시해 줘." },
  { name: "modeling lookup", prompt: "저장된 AAPL 최신 10-K의 모델링 1·2·3 단계 게시 상태를 읽고 각 단계의 검색 가능 범위를 알려줘. 새 모델링이나 수집은 실행하지 마." },
];

for (const { name, prompt } of cases) {
  test(`unified SEC ${name}`, async ({ page }) => {
    test.skip(!process.env.SEC_LIVE_BASE_URL, "Requires an explicitly owned live stack and provider.");
    test.setTimeout(180_000);
    await page.goto("/deep-agent-chat");
    const composer = page.getByRole("textbox", { name: "메시지를 입력하세요", exact: true });
    await composer.fill(prompt);
    const completed = page.waitForResponse(response =>
      /\/api\/fastapi-langgraph\/threads\/[^/]+\/runs\/[^/]+$/.test(new URL(response.url()).pathname)
      && response.request().method() === "GET", { timeout: 150_000 });
    await composer.press("Enter");
    expect(await (await completed).json()).toMatchObject({ status: "success" });
    await expect(page.getByRole("region", { name: "Deep Agent Chat" }).getByRole("alert")).toHaveCount(0);
    if (name === "filing research") {
      await expect(page.locator('a[href*="sec.gov/Archives/edgar/data/320193/"]').first()).toBeVisible();
    } else {
      await expect(page.getByRole("button", { name: "Behind the scenes" })).toBeVisible();
      await page.getByRole("button", { name: "Behind the scenes" }).click();
      await expect(page.getByText(/Used |Completed /).first()).toBeVisible();
    }
  });
}
