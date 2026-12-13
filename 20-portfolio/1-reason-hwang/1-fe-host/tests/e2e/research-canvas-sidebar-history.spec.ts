import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "./fixtures/canvas-session";
import { mockCanvasDrafts } from "./fixtures/research-canvas-drafts";

const secondPageCursor = "older-history";
const recentHistory = Array.from({ length: 20 }, (_, index) => ({
  id: `history-${index + 1}`,
  threadId: randomUUID(),
  title: `저장된 대화 ${index + 1}`,
}));
const olderConversation = {
  id: "older-conversation",
  threadId: randomUUID(),
  title: "이전 시장 분석",
};

async function mockHistory(page: Page, { failOnce = false } = {}) {
  const drafts = await mockCanvasDrafts(page, {
    initial: {
      ...olderConversation,
      blocks: [],
      conversation: [{ question: "시장 흐름을 설명해 주세요", answer: "저장된 시장 분석입니다." }],
    },
  });
  const requestedCursors: (string | null)[] = [];
  await page.route(url => url.pathname === "/api/research-canvas/threads", route => {
    const cursor = new URL(route.request().url()).searchParams.get("cursor");
    requestedCursors.push(cursor);
    if (cursor === null) {
      return route.fulfill({ json: { items: recentHistory, nextCursor: secondPageCursor } });
    }
    if (cursor !== secondPageCursor) return route.fulfill({ status: 400, json: { error: "Unexpected cursor" } });
    if (failOnce) {
      failOnce = false;
      return route.fulfill({ status: 503, json: { error: "Thread index unavailable" } });
    }
    return route.fulfill({ json: { items: [olderConversation], nextCursor: null } });
  });
  return { requestedCursors, reads: drafts.reads };
}

test("loads older conversations when the sidebar reaches the end and opens the selected draft", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 520 });
  const { requestedCursors, reads } = await mockHistory(page);
  await page.goto("/research-canvas");

  const sidebar = page.locator('[data-slot="sidebar-inner"]');
  const tools = sidebar.getByRole("button", { name: "개발 도구" });
  const history = sidebar.getByRole("region", { name: "대화 기록" });
  await expect(tools).toHaveAttribute("aria-expanded", "false");
  await expect(history.getByRole("button", { name: recentHistory[0].title, exact: true })).toBeVisible();
  const historyFollowsTools = await tools.evaluate((button, region) =>
    Boolean(button.compareDocumentPosition(region!) & Node.DOCUMENT_POSITION_FOLLOWING),
    await history.elementHandle(),
  );
  expect(historyFollowsTools).toBe(true);
  expect(requestedCursors).toEqual([null]);
  const older = history.getByRole("button", { name: olderConversation.title });
  await expect(older).toHaveCount(0);

  const scrollArea = sidebar.locator('[data-slot="sidebar-content"]');
  await scrollArea.hover();
  await page.mouse.wheel(0, 2_000);
  await expect(older).toBeInViewport();
  expect(requestedCursors).toEqual([null, secondPageCursor]);
  await expect(history.getByRole("button", { name: "대화 기록 더 보기" })).toHaveCount(0);

  await older.click();
  await expect(page.getByRole("heading", { name: olderConversation.title, exact: true })).toBeVisible();
  await expect(page.getByRole("log", { name: "질문 및 답변" })).toContainText("저장된 시장 분석입니다.");
  await expect(older).toHaveAttribute("aria-current", "true");
  expect(reads).toContain(olderConversation.threadId);
});

test("allows retrying a failed page from the mobile sidebar and closes it on selection", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 620 });
  const { requestedCursors } = await mockHistory(page, { failOnce: true });
  await page.goto("/research-canvas");
  await page.locator('[data-slot="sidebar-trigger"]:visible').click();

  const sidebar = page.getByRole("dialog");
  const history = sidebar.getByRole("region", { name: "대화 기록" });
  const first = history.getByRole("button", { name: recentHistory[0].title, exact: true });
  await expect(first).toBeVisible();
  await sidebar.locator('[data-slot="sidebar-content"]').evaluate(node => { node.scrollTop = node.scrollHeight; });
  const retry = history.getByRole("button", { name: "다시 시도", exact: true });
  await expect(retry).toBeVisible();
  await expect(first).toBeVisible();
  await retry.click();

  const older = history.getByRole("button", { name: olderConversation.title });
  await expect(older).toBeVisible();
  expect(requestedCursors).toEqual([null, secondPageCursor, secondPageCursor]);
  await older.click();
  await expect(sidebar).toHaveCount(0);
  await expect(page.getByRole("heading", { name: olderConversation.title, exact: true })).toBeVisible();
});
