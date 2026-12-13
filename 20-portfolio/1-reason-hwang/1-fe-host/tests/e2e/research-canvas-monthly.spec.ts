import { readFileSync } from "node:fs";
import { expect, test } from "./fixtures/canvas-session";
import { mockCanvasDrafts } from "./fixtures/research-canvas-drafts";

test("monthly inflation retains calendar gaps, source links and selected view after reload", async ({ page }) => {
  const input = process.env.QA19;
  test.skip(!input, "Requires isolated graph capture for the fixed monthly monitor.");
  const { document } = JSON.parse(readFileSync(input!, "utf8"));
  const threadId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaa19";
  const fixture = await mockCanvasDrafts(page, { initial: { ...document, id: "monthly", threadId, conversation: [] } });
  await page.goto("/research-canvas?thread=" + threadId);
  const canvas = page.getByRole("region", { name: "분석 캔버스" });
  const chart = canvas.locator(".iui-chart svg").first();
  const toggle = canvas.getByText("월별 표 펼치기 · 36행", { exact: true });
  const rows = canvas.locator("table tbody tr");
  await expect(chart).toBeVisible({ timeout: 25000 });
  await toggle.click();
  for (const mode of ["yoy", "mom", "reload"]) {
    if (mode === "mom") await canvas.getByText("MoM · 전월비", { exact: true }).click();
    if (mode === "reload") {
      await expect.poll(() => fixture.writes.length).toBeGreaterThan(0);
      await expect(canvas.getByText("저장됨", { exact: true }).first()).toBeVisible();
      await page.reload();
    }
    await expect(rows).toHaveCount(36);
    const cells = await rows.evaluateAll(items => items.map(row => Array.from(row.querySelectorAll("td"), td => td.innerText)));
    const paths = await chart.locator('path[stroke-width="2.2"]').evaluateAll(lines => lines.map(line => line.getAttribute("d")?.split("L").length));
    console.log(mode, cells.slice(-2), paths);
    expect(new Set(cells.map(row => row[0])).size).toBe(36);
    for (const series of ["CPIAUCSL", "CPILFESL", "PCEPI", "PCEPILFE"]) {
      await expect(canvas.locator('a[href="https://fred.stlouisfed.org/series/' + series + '"]').first()).toBeVisible();
    }
    const lengths: number[] = [];
    for (let column = 1; column <= 4; column++) {
      let segment = 0;
      for (const row of cells) {
        if (row[column] !== "—") segment++;
        else {
          if (segment > 1) lengths.push(segment);
          segment = 0;
        }
      }
      if (segment > 1) lengths.push(segment);
    }
    expect(paths).toEqual(lengths);
    const selected = mode === "yoy" ? "YoY · 전년동월비" : "MoM · 전월비";
    await expect(canvas.getByText(selected, { exact: true })).toHaveAttribute("aria-pressed", "true");
    const tableLine = document.program.split("\n").find((s: string) => s.includes((mode === "yoy" ? "_rows" : "_changes") + "_table = Table("));
    expect(cells).toEqual(JSON.parse("[" + tableLine.split(" = Table(")[1].slice(0, -1) + "]")[1]);
  }
  await toggle.click();
  await expect(rows).toHaveCount(0);
});
