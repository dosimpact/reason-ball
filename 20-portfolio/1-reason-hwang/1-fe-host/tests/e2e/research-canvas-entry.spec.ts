import { expect, test } from "./fixtures/canvas-session";
import { mockCanvasDrafts } from "./fixtures/research-canvas-drafts";

const saved = {
  id: "saved-entry", threadId: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
  title: "저장된 진입 캔버스", ticker: "", blocks: [], conversation: [],
};

for (const privateUrl of ["thread", "id"]) {
  test(`opens on explicit ${privateUrl} navigation and restores the same draft on reload`, async ({ page }) => {
    const fixture = await mockCanvasDrafts(page, { initial: saved });
    await page.addInitScript(canvas => {
      if (!localStorage.getItem("research-canvas-v1")) {
        localStorage.setItem("research-canvas-v1", JSON.stringify([canvas]));
      }
    }, { ...saved, id: "legacy-only", title: "숨겨진 과거 작업본" });

    const home = page.getByRole("heading", { name: "분석을 한 캔버스에서.", exact: true });
    const picker = page.getByRole("combobox", { name: "저장된 캔버스", exact: true });
    const workspace = page.getByRole("region", { name: "분석 캔버스", exact: true });
    const heading = workspace.getByRole("heading", { name: saved.title, exact: true });
    const entry = `/research-canvas?${privateUrl}=${privateUrl === "thread" ? saved.threadId : saved.id}`;

    await page.goto("/");
    await expect(page).toHaveURL(/\/research-canvas$/);
    await expect(home).toBeVisible();
    await expect(picker).toBeVisible();
    await expect(picker.locator('option[value="legacy-only"]')).toHaveCount(0);
    await expect(workspace).toHaveCount(0);
    expect(fixture.reads).toEqual([]);

    await page.goto(entry.replace("/research-canvas", "/"));
    await expect(heading).toBeVisible();
    expect(fixture.reads).toEqual([saved.threadId]);

    // Opening a private canvas normalizes its URL. Reload the original URL form.
    await page.evaluate(url => history.replaceState(null, "", url), entry);
    await page.reload();
    await expect(page).toHaveURL(new RegExp("thread=" + saved.threadId));
    await expect(heading).toBeVisible();
    expect(fixture.reads).toEqual([saved.threadId, saved.threadId]);
    expect(fixture.writes).toEqual([]);
  });
}

test("a successful retry removes the draft loading error without navigating away", async ({ page }) => {
  const fixture = await mockCanvasDrafts(page, { initial: saved });
  await page.route("**/api/fastapi-langgraph/research-canvas/drafts/*", route =>
    route.fulfill({ status: 500, json: { detail: "작업본 조회 오류" } }), { times: 1 });
  await page.goto(`/research-canvas?thread=${saved.threadId}`);
  const retry = page.getByRole("button", { name: "캔버스 다시 불러오기" });
  await expect(page.locator(".research-canvas-feedback[role=alert]")).toBeVisible();
  await retry.click();
  await expect(page.getByRole("heading", { name: saved.title, exact: true })).toBeVisible();
  await expect(retry).toHaveCount(0);
  await expect(page.locator(".research-canvas-feedback[role=alert]")).toHaveCount(0);
  expect(fixture.writes).toEqual([]);
});

test("shortens binary32 noise without changing the valuation binding", async ({ page }) => {
  const program = [
    'root = Col([scenario],3)',
    'scenario = Card([editor, raw, precise])',
    '$price = 17.34000015258789',
    '$custom = 0.123456789',
    'editor = Input($price,"현재 주가","number")',
    'raw = Text("원본 " + $price)',
    'precise = Input($custom,"직접 입력","number")',
  ].join("\n");
  await mockCanvasDrafts(page, { initial: { ...saved, program, blocks: [{ id: "editor-test", title: "시세", declaration: "scenario", pinned: false, layout: { x: 0, y: 0, w: 24, h: 10 } }] } });
  await page.goto(`/research-canvas?thread=${saved.threadId}`);
  const editor = page.getByLabel("현재 주가", { exact: true });
  await expect(editor).toHaveValue("17.34");
  await editor.focus();
  await editor.blur();
  await expect(page.getByText("원본 17.34000015258789", { exact: true })).toBeVisible();
  await expect(page.getByLabel("직접 입력", { exact: true })).toHaveValue("0.123456789");
  await editor.click();
  await editor.fill("19.1256789");
  await expect(editor).toHaveValue("19.1256789");
  await editor.blur();
  await expect(page.getByText("원본 19.1256789", { exact: true })).toBeVisible();
});
