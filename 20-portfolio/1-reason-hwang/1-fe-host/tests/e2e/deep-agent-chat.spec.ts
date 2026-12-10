import { expect, test } from "@playwright/test";
import { mockUnifiedChat } from "./unified-chat-fixture";

test("one sidebar entry serves market and SEC questions in the same thread", async ({ page }) => {
  let finishDiscovery = () => {};
  const beforeDiscovery = new Promise<void>(resolve => { finishDiscovery = resolve; });
  const calls = await mockUnifiedChat(page, { beforeDiscovery });
  await page.goto("/");
  await page.getByRole("button", { name: "개발 도구" }).click();
  const aiChat = page.locator('[data-slot="sidebar-group"]').filter({ has: page.getByText("AI Chat", { exact: true }) });
  await expect(aiChat.getByRole("link")).toHaveCount(1);
  await aiChat.getByRole("link", { name: "Deep Agent Chat", exact: true }).click();
  await expect(page).toHaveURL("/deep-agent-chat");
  const title = page.getByRole("heading", { level: 1, name: "Deep Agent Chat", exact: true });
  await expect(title).toBeVisible();
  expect(await title.evaluate(node => node.closest("header")?.getBoundingClientRect().height)).toBeLessThan(60);
  await expect(page.getByRole("combobox", { name: "LangGraph 에이전트" })).toHaveCount(0);
  const composer = page.getByRole("textbox", { name: "메시지를 입력하세요", exact: true });
  try {
    await expect(page.getByText("에이전트 연결 확인 중…", { exact: true })).toBeVisible();
    await expect(composer).toBeDisabled();
    await expect(page.getByRole("button", { name: "AAPL 일봉 분석", exact: true })).toHaveCount(0);
  } finally {
    finishDiscovery();
  }
  await expect(composer).toBeEnabled();

  await page.getByRole("button", { name: "AAPL 일봉 분석", exact: true }).click();
  await expect(page.getByText("OpenUI 파동 분석 테스트", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Canvas에 추가", exact: true }).click();
  await expect(page.getByRole("region", { name: "기술적 분석 Canvas" })).toBeVisible();
  await composer.fill("같은 기업의 저장된 최신 10-K를 찾아줘.");
  await composer.press("Enter");
  await expect.poll(() => calls.filter(call => call.path.endsWith("/runs/stream")).length).toBe(2);
  const runs = calls.filter(call => call.path.endsWith("/runs/stream"));
  expect(runs.every(call => call.body.assistant_id === "unified_chat_agent")).toBe(true);
  for (const run of runs) expect(run.body.input).not.toHaveProperty("canvas_context");
  expect(new Set(runs.map(call => call.path)).size).toBe(1);
  expect(calls.filter(call => call.path.endsWith("/threads"))).toHaveLength(1);
  expect(calls.find(call => call.path.endsWith("/threads"))?.body.metadata).toMatchObject({
    graph_id: "unified_chat_agent",
    runtime: "fastapi",
  });
});

test("missing unified graph never falls back and retry restores it", async ({ page }) => {
  const calls = await mockUnifiedChat(page, { missing: true });
  await page.goto("/deep-agent-chat");
  await expect(page.getByRole("alert").filter({ hasText: "실행 서버에 등록되어 있지 않습니다." })).toBeVisible();
  await page.getByRole("button", { name: "AAPL 일봉 분석", exact: true }).click();
  expect(calls.some(call => call.path.endsWith("/runs/stream") || call.path.endsWith("/threads"))).toBe(false);
  await page.unroute("**/api/fastapi-langgraph/**");
  const restored = await mockUnifiedChat(page);
  await page.getByRole("button", { name: "목록 다시 불러오기", exact: true }).click();
  await expect(page.getByRole("alert").filter({ hasText: "실행 서버에 등록되어 있지 않습니다." })).toHaveCount(0);
  await page.getByRole("button", { name: "AAPL 일봉 분석", exact: true }).click();
  await expect(page.getByText("OpenUI 파동 분석 테스트", { exact: true })).toBeVisible();
  expect(restored.find(call => call.path.endsWith("/runs/stream"))?.body.assistant_id).toBe("unified_chat_agent");
});

test("legacy bookmarks redirect and the unified entry is usable on mobile", async ({ page }) => {
  await mockUnifiedChat(page);
  for (const path of ["/technical-analysis", "/technical-analysis/canvas", "/talib-chat", "/sec-api-agent", "/sec-chat", "/sec-modeling-chat"]) {
    await page.goto(`${path}?source=bookmark`);
    await expect(page).toHaveURL("/deep-agent-chat?source=bookmark");
  }
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "메뉴 열기", exact: true }).click();
  const sidebar = page.getByRole("dialog", { name: "Sidebar", exact: true });
  await expect(sidebar.getByRole("link", { name: "Deep Agent Chat", exact: true })).toHaveAttribute("aria-current", "page");
  await expect(sidebar.getByRole("link", { name: "리서치 캔버스", exact: true })).toHaveAttribute("href", "/research-canvas");
  await sidebar.getByRole("link", { name: "Deep Agent Chat", exact: true }).click();
  await expect(sidebar).toHaveCount(0);
  const composer = page.getByRole("textbox", { name: "메시지를 입력하세요", exact: true });
  await expect(composer).toBeVisible();
  await composer.fill("모바일에서 작성한 초안");
  await page.getByRole("button", { name: "대화 기록 열기", exact: true }).click();
  const history = page.getByRole("dialog", { name: "대화 기록", exact: true });
  await expect(history).toBeVisible();
  await history.getByRole("button", { name: "새 대화", exact: true }).click();
  await expect(history).toBeHidden();
  await expect(composer).toHaveValue("");
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 2)).toBe(true);
});

test("opening mobile history refreshes conversations saved in another session", async ({ page }) => {
  let saved = false;
  let historyRequests = 0;
  await page.setViewportSize({ width: 390, height: 844 });
  await mockUnifiedChat(page);
  await page.route("**/api/fastapi-langgraph/threads/search", route => {
    const { metadata } = route.request().postDataJSON();
    if (metadata.graph_id !== "unified_chat_agent") return route.fulfill({ json: [] });
    historyRequests++;
    return route.fulfill({ json: saved ? [{
      thread_id: "saved-in-another-session",
      created_at: "2026-12-10T00:00:00Z",
      updated_at: "2026-12-10T00:00:00Z",
      status: "idle",
      metadata: { source: "host-chat", runtime: "fastapi", graph_id: "unified_chat_agent", title: "다른 세션에서 저장한 대화" },
    }] : [] });
  });
  await page.goto("/deep-agent-chat");
  await expect.poll(() => historyRequests).toBe(1);
  saved = true;

  await page.getByRole("button", { name: "대화 기록 열기", exact: true }).click();
  const history = page.getByRole("dialog", { name: "대화 기록", exact: true });
  await expect(history.getByRole("button", { name: /다른 세션에서 저장한 대화/ })).toBeVisible();
});
