import { test, expect } from "@playwright/test";

test("guest session survives refresh and ends at logout", async ({ page }) => {
  await page.goto("/research-canvas");
  await page.getByRole("button", { name: "게스트로 시작" }).click();
  const logout = page.getByRole("button", { name: "로그아웃" });
  await expect(logout).toBeVisible();
  await page.reload();
  await expect(logout).toBeVisible();
  page.once("dialog", dialog => dialog.accept());
  await logout.click();
  await expect(page.getByRole("button", { name: "게스트로 시작" })).toBeVisible();
  expect((await page.request.get("/api/research-canvas/threads")).status()).toBe(401);
});

test("two guest contexts cannot read or change each other's private drafts", async ({ page, browser, baseURL }) => {
  test.skip(!process.env.CANVAS_AUTH_INTEGRATION, "Needs a disposable FastAPI server");
  const visitor = await browser.newContext({ baseURL });
  const api = "/api/fastapi-langgraph";
  let id: string | undefined;
  try {
    for (const client of [page.request, visitor.request]) {
      const result = await client.post("/api/auth/guest", { maxRedirects: 0 });
      expect(result.headers().location).toBe("/research-canvas");
    }
    const created = await page.request.post(api + "/threads", { data: { graph_id: "research_canvas_agent" } });
    expect(created.ok()).toBeTruthy();
    id = (await created.json()).thread_id;
    const draft = api + "/research-canvas/drafts/" + id;
    const data = { expectedRevision: 0, changes: {
      id: "only-me", title: "Private draft", ticker: "", blocks: [], conversation: [],
    } };
    const saved = await page.request.patch(draft, { data });
    expect(saved.status()).toBe(200);
    await page.goto("/research-canvas");
    await expect(page.getByText("Private draft", { exact: true }).last()).toBeVisible();
    const other = await visitor.newPage();
    await other.goto("/research-canvas?thread=" + id);
    await expect(other.getByText("Private draft")).toHaveCount(0);
    expect((await visitor.request.get(draft)).status()).toBe(404);
    expect((await visitor.request.patch(draft, { data })).status()).toBe(404);
    expect((await visitor.request.get(api + "/threads/" + id + "/state")).status()).toBe(404);
    expect((await visitor.request.post(api + "/threads/" + id + "/runs/stream")).status()).toBe(404);
    expect((await visitor.request.get("/api/research-canvas/threads")).ok()).toBeTruthy();
    expect((await page.request.get(draft)).status()).toBe(200);
  } finally {
    if (id) await page.request.delete(api + "/threads/" + id);
    await visitor.close();
  }
});

test("invalid cookies and a foreign origin cannot authorize a guest operation", async ({ page, baseURL }) => {
  await page.context().addCookies([{ url: baseURL!, name: "sb-127-auth-token", value: "invalid" }]);
  expect((await page.request.get("/api/research-canvas/threads")).status()).toBe(401);
  const result = await page.request.post("/api/auth/guest", {
    headers: { Origin: "https://unrelated.invalid" }, maxRedirects: 0,
  });
  expect(result.status()).toBe(403);
});
