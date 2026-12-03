import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";
import { reloadAndOpenSavedCanvas, mockCanvasDrafts } from "./fixtures/research-canvas-drafts";

test("renames a saved Research Canvas without changing other draft fields", async ({ page }) => {
  // Given a saved draft with an existing title and ticker.
  const threadId = randomUUID();
  const original = {
    id: "editable-title", threadId, title: "원래 캔버스", ticker: "AAPL", blocks: [], conversation: [],
  };
  const fixture = await mockCanvasDrafts(page, { initial: original });
  await page.route(`**/api/fastapi-langgraph/threads/${threadId}`, route => route.fulfill({ json: { status: "idle" } }));
  await page.goto(`/research-canvas?thread=${threadId}`);
  const editTitle = page.getByRole("button", { name: "캔버스 제목 수정", exact: true });
  const title = page.getByRole("textbox", { name: "캔버스 제목", exact: true });
  const save = page.getByRole("button", { name: "저장", exact: true });
  const heading = page.getByRole("heading", { name: original.title, exact: true });
  await expect(heading).toBeVisible();

  // When a blank title is entered or an edit is discarded, no draft write occurs.
  await editTitle.click();
  await expect(title).toBeFocused();
  await expect(title).toHaveValue(original.title);
  await title.fill("   ");
  await expect(save).toBeDisabled();
  await title.press("Enter");
  await expect(title).toBeVisible();
  await title.fill("저장하지 않을 제목");
  await title.press("Escape");
  await expect(title).toBeHidden();
  await expect(heading).toBeVisible();
  expect(fixture.writes).toEqual([]);

  // When a valid title is submitted, only the trimmed title is patched at the current revision.
  const renamed = "분기 실적 비교";
  await editTitle.click();
  await title.fill(`  ${renamed}  `);
  const patch = page.waitForResponse(response =>
    response.request().method() === "PATCH" &&
    new URL(response.url()).pathname.endsWith(`/research-canvas/drafts/${threadId}`),
  );
  await save.click();
  expect((await patch).ok()).toBe(true);

  // Then the heading and saved menu show the title, including after a reload.
  const renamedHeading = page.getByRole("heading", { name: renamed, exact: true });
  await expect(renamedHeading).toBeVisible();
  const saved = page.getByRole("button", { name: "저장된 캔버스", exact: true });
  const menu = page.getByRole("menu", { name: "저장된 캔버스" });
  await saved.click();
  await expect(menu.getByRole("menuitemradio", { name: renamed, exact: true })).toBeChecked();
  await reloadAndOpenSavedCanvas(page);
  await expect(renamedHeading).toBeVisible();
  await expect(page.getByRole("button", { name: "연결 종목 AAPL", exact: true })).toBeEnabled();
  expect(fixture.writes).toEqual([{ expectedRevision: 1, changes: { title: renamed } }]);
});
