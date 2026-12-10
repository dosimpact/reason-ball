import { expect, test } from "@playwright/test";
import { mockUnifiedChat } from "./unified-chat-fixture";

test("SEC company search shows the tool activity, answer, and filing source", async ({ page }) => {
  await mockUnifiedChat(page, {
    reply: {
      event: "values",
      data: {
        messages: [
          { type: "human", id: "question", content: "저장된 SEC 기업에서 AAPL을 찾아 CIK와 회사명을 확인해 줘." },
          { type: "ai", id: "call", content: "", tool_calls: [{ id: "lookup", name: "search_sec_companies", args: { ticker: "AAPL" } }] },
          { type: "tool", id: "result", name: "search_sec_companies", tool_call_id: "lookup", content: '{"ticker":"AAPL","cik":"0000320193"}' },
          { type: "ai", id: "answer", content: "**Apple Inc.** · 0000320193 · [SEC 10-K](https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/aapl-20250927.htm)" },
        ],
        presentation: { id: "apple", program: 'root = Title("기업 조회 결과", "lg")' },
      },
    },
  });
  await page.goto("/deep-agent-chat");
  await page.getByText("기업 · 공시 찾기", { exact: true }).click();
  await page.getByRole("button", { name: "AAPL 기업 찾기", exact: true }).click();
  await expect(page.getByRole("heading", { name: "기업 조회 결과" })).toBeVisible();
  await expect(page.getByRole("link", { name: "SEC 10-K", exact: true })).toHaveAttribute("href", /^https:\/\/www\.sec\.gov\/Archives/);
  await page.getByRole("button", { name: "Behind the scenes", exact: true }).click();
  await expect(page.getByText("Used search sec companies").first()).toBeVisible();
});

test("upstream SEC failure is visible and a new conversation remains available", async ({ page }) => {
  await mockUnifiedChat(page, { reply: { event: "error", data: { message: "SEC test failure" } } });
  await page.goto("/deep-agent-chat");
  await page.getByText("기업 · 공시 찾기", { exact: true }).click();
  await page.getByRole("button", { name: "AAPL 기업 찾기", exact: true }).click();
  await expect(page.getByText(/SEC test failure/).first()).toBeVisible();
  await expect(page.getByRole("textbox", { name: "메시지를 입력하세요", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "새 대화", exact: true }).click();
  await page.getByText("기업 · 공시 찾기", { exact: true }).click();
  await expect(page.getByRole("button", { name: "AAPL 기업 찾기", exact: true })).toBeVisible();
});
