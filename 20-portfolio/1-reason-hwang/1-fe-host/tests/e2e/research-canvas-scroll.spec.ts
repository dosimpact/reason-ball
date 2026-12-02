import { expect, test } from "@playwright/test";
import { mockCanvasDrafts, type DraftRunInput } from "./fixtures/research-canvas-drafts";

test("Research Canvas chat keeps the reading position until the user returns to the bottom", async ({ page }) => {
  const readingQuestion = "위에서 읽는 동안 응답";
  const latestQuestion = "최신 답변 따라가기";
  const threadId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
  const draft = await mockCanvasDrafts(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript(threadId => {
    localStorage.setItem("research-canvas-v1", JSON.stringify([{
      id: "scroll-fixture",
      title: "스크롤 검증",
      ticker: "NVDA",
      threadId,
      blocks: [],
      conversation: Array.from({ length: 18 }, (_, index) => ({
        question: `이전 질문 ${index + 1}`,
        answer: `이전 답변 ${index + 1}`,
      })),
    }]));
  }, threadId);

  const { promise: heldAnswer, resolve: releaseAnswer } = Promise.withResolvers<void>();
  await page.route("**/api/fastapi-langgraph/**/runs/stream", async route => {
    const { input } = route.request().postDataJSON() as { input: DraftRunInput };
    const { question } = input;
    if (question === readingQuestion) await heldAnswer;
    const answer = `${question} 완료`;
    draft.commit(threadId, input, answer);
    const data = JSON.stringify({ type: "done", answer });
    await route.fulfill({
      contentType: "text/event-stream",
      body: `event: custom\ndata: ${data}\n\n`,
    });
  });

  await page.goto("/research-canvas?id=scroll-fixture");
  const log = page.getByRole("log", { name: "질문 및 답변" });
  const composer = page.getByRole("textbox", { name: "새 블록 추가 또는 질문" });
  const send = page.getByRole("button", { name: "보내기" });
  const firstQuestion = log.getByText("질문 이전 질문 1", { exact: true });
  const distanceFromBottom = () => log.evaluate(log => log.scrollHeight - log.clientHeight - log.scrollTop);

  await expect(log.getByText("이전 답변 18")).toBeInViewport();
  await expect.poll(distanceFromBottom).toBeLessThanOrEqual(1);
  try {
    await composer.fill(readingQuestion);
    await send.click();
    await expect(page.getByRole("button", { name: "취소" })).toBeVisible();
    await log.hover();
    await page.mouse.wheel(0, -10_000);
    await expect(firstQuestion).toBeInViewport();
  } finally {
    releaseAnswer();
  }

  await expect(log.getByText(`${readingQuestion} 완료`)).toBeAttached();
  await expect(firstQuestion).toBeInViewport();
  await expect.poll(() => log.evaluate(log => log.scrollTop)).toBe(0);

  await log.hover();
  await page.mouse.wheel(0, 10_000);
  await expect.poll(distanceFromBottom).toBeLessThanOrEqual(1);
  await composer.fill(latestQuestion);
  await send.click();
  await expect(log.getByText(`${latestQuestion} 완료`)).toBeInViewport();
  await expect.poll(distanceFromBottom).toBeLessThanOrEqual(1);
});
