import { expect, test, type Page } from "@playwright/test";

async function openOwners(page: Page) {
  await page.goto("/research-canvas", { waitUntil: "domcontentloaded" });
  await page.getByRole("combobox", { name: "저장된 캔버스" }).locator('option[value="ready"]').waitFor({ state: "attached" });
  await page.getByRole("navigation", { name: "리서치 캔버스 메뉴" }).getByRole("button", { name: "라이브러리" }).click();
  await page.getByRole("button", { name: "내가 공유한 캔버스", exact: true }).click();
}

test("two tabs retain independent share edits and propagate revocation", async ({ page, context }) => {
  await context.addInitScript(() => {
    if (!location.protocol.startsWith("http")) return;
    localStorage.setItem("research-canvas-v1", JSON.stringify([{ id: "ready", title: "ready", blocks: [], conversation: [] }]));
    const key = "analysis-desk-owners-v1";
    if (localStorage.getItem(key)) return;
    localStorage.setItem(key, JSON.stringify(["Alpha", "Beta"].map(title => ({
      id: title, title, topic: "", listed: true, imports: 0, updatedAt: "2026-12-01", ownerToken: title + "-token",
    }))));
  });
  await context.route("**/api/research-canvas/shares?**", route => route.fulfill({ json: { items: [] } }));
  await context.route("**/api/research-canvas/shares/*", route => {
    const id = new URL(route.request().url()).pathname.split("/").at(-1);
    expect(route.request().headers().authorization).toBe("Bearer " + id + "-token");
    return route.fulfill({ json: {} });
  });
  const second = await context.newPage();
  try {
    await Promise.all([openOwners(page), openOwners(second)]);
    for (const [tab, title] of [[page, "Alpha"], [second, "Beta"]] as const) {
      await tab.getByRole("article").filter({ hasText: title }).getByRole("button", { name: "관리" }).click();
      await tab.getByLabel("제목", { exact: true }).fill(title + " edited");
    }
    await Promise.all([page, second].map(tab => tab.getByRole("button", { name: "저장", exact: true }).click()));
    for (const tab of [page, second]) {
      for (const title of ["Alpha edited", "Beta edited"]) {
        await expect(tab.getByRole("heading", { name: title, exact: true })).toBeVisible();
      }
      await tab.getByRole("article").filter({ hasText: "Alpha edited" }).getByRole("button", { name: "관리" }).click();
    }
    page.once("dialog", dialog => dialog.accept());
    await page.getByRole("button", { name: "공유 중지", exact: true }).click();
    await expect(second.getByRole("heading", { name: "공유 설정" })).toBeHidden();
    await expect(second.getByRole("heading", { name: "Alpha edited" })).toBeHidden();
    await openOwners(second);
    await expect(second.getByRole("article")).toHaveCount(1);
    await expect(second.getByRole("heading", { name: "Beta edited" })).toBeVisible();
  } finally {
    await second.close();
  }
});
