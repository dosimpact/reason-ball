import { expect, test } from "./fixtures/canvas-session";

test("a live dashboard follows saved edits across browsers and can be revoked", async ({ browser, page, baseURL }) => {
  test.skip(!process.env.SEC_LIVE_BASE_URL, "Requires an isolated Host and FastAPI with thread storage");
  test.setTimeout(90_000);
  const request = page.request;
  const threads = "/api/fastapi-langgraph/threads";
  const created = await request.post(threads, { data: { graph_id: "research_canvas_agent" } });
  expect(created.ok()).toBeTruthy();
  const { thread_id: thread } = await created.json();
  const draft = `/api/fastapi-langgraph/research-canvas/drafts/${thread}`;
  const settings = `/api/research-canvas/dashboards/${thread}/share`;
  const visitor = await browser.newContext({ baseURL, viewport: { width: 390, height: 844 } });
  try {
    const saved = await request.patch(draft, { data: { expectedRevision: 0, changes: {
      id: "editor-" + thread, title: "공유 회귀", conversation: [],
      program: 'root = Col([note])\nnote = Card([Text("첫 번째 메모")])',
      blocks: [{ id: "note", declaration: "note", title: "메모", pinned: false, layout: { x: 0, y: 0, w: 24, h: 10 } }],
    } } });
    expect(saved.ok(), await saved.text()).toBeTruthy();
    const editUrl = "/research-canvas?thread=" + thread;
    await page.goto(editUrl);
    await page.getByRole("button", { name: "공유", exact: true }).click();
    await expect(page.getByLabel("라이브러리에 표시")).not.toBeChecked();
    await page.getByText("공유 링크 만들기", { exact: true }).click();
    const link = await page.getByLabel("공유 링크", { exact: true }).inputValue();
    expect(link).not.toContain(thread);
    const view = await visitor.newPage();
    const writes: string[] = [];
    view.on("request", r => { if (r.url().includes("/api/") && r.method() !== "GET") writes.push(r.url()); });
    await view.goto(link);
    await expect(view.getByText("첫 번째 메모", { exact: true })).toBeVisible();
    await expect(view.getByText(/내 캔버스로 가져오기|분석 대화|Toggle Sidebar/)).toHaveCount(0);
    await expect(view.getByRole("button", { name: "인쇄" })).toBeVisible();
    expect(await view.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    expect((await visitor.request.get(draft)).status()).toBe(401);
    const second = await page.context().newPage();
    await second.goto(editUrl);
    await second.getByRole("button", { name: "캔버스 제목 수정" }).click();
    const title = second.getByLabel("캔버스 제목", { exact: true });
    await title.fill("변경된 제목");
    await title.press("Enter");
    await expect(second.getByRole("heading", { level: 1 })).toContainText("변경된 제목");
    await expect(view.getByRole("heading", { level: 1 })).toHaveText("공유 회귀");
    await view.reload();
    await expect(view.getByRole("heading", { level: 1 })).toHaveText("변경된 제목");
    await second.getByRole("button", { name: "공유", exact: true }).click();
    await expect(second.getByLabel("공유 링크", { exact: true })).toHaveValue(link);
    second.once("dialog", dialog => dialog.accept());
    await second.getByText("공유 중지", { exact: true }).click();
    await expect(second.getByText("공유 링크 만들기", { exact: true })).toBeVisible();
    await view.reload();
    await expect(view.getByText("이 공유 링크를 열 수 없습니다.")).toBeVisible();
    expect(writes).toEqual([]);
  } finally {
    await visitor.close();
    await request.delete(settings);
    await request.delete(threads + "/" + thread);
  }
});
