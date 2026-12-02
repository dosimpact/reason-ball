import { expect, test, type Locator } from "@playwright/test";
import { mockCanvasDrafts } from "./fixtures/research-canvas-drafts";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";
import { researchCanvasExamples } from "../../src/shared/ui/intelligent-ui/research-canvas-examples";

const samples = [
  ["text-card", "실적 검토"], ["markdown", "분석 메모"], ["disclosure", "예시 발췌"],
  ["stat", "+8.4%"], ["table", "기업 A"], ["line-bar", "canvas"],
  ["pie", "svg[aria-label^=pie] path"], ["radar", "svg polygon"],
  ["waterfall", "output"], ["sankey", "svg path"], ["heatmap", "table tbody td"],
  ["treemap", "svg rect"], ["scatter", "svg circle"],
] as const;

function specimen(panel: Locator, id: string, marker: string) {
  if (["text-card", "markdown", "disclosure", "stat", "table"].includes(id)) {
    return panel.getByText(marker, { exact: id !== "disclosure" }).first();
  }
  return panel.locator(".research-canvas-block-content").locator(marker).first();
}

test("renders every reference component on the research canvas", async ({ page }, testInfo) => {
  const evidence = process.env.CANVAS_SCREENSHOT_DIR ?? testInfo.outputPath("components");
  await mkdir(evidence, { recursive: true });
  await page.setViewportSize({ width: 1680, height: 1080 });
  const panelHeights: Record<string, number> = { waterfall: 24, sankey: 17, treemap: 18, radar: 18, "line-bar": 13, pie: 10, scatter: 10 };
  const canvases = samples.map(([id]) => {
    const example = researchCanvasExamples.find(item => item.id === `research-canvas-${id}`)!;
    return { id, title: example.title, ticker: "", program: example.code, conversation: [], blocks: [{
      id: "example", declaration: "sample", title: example.title, pinned: false,
      layout: { x: 0, y: 0, w: 24, h: panelHeights[id] ?? 6 },
    }] };
  });
  await mockCanvasDrafts(page);
  await page.addInitScript(items => localStorage.setItem("research-canvas-v1", JSON.stringify(items)), canvases);
  for (const [id, marker] of samples) {
    await test.step(id, async () => {
      await page.goto(`/research-canvas?id=${id}`);
      const canvas = page.getByRole("region", { name: "분석 캔버스" });
      const panel = canvas.getByRole("article").first();
      await expect(page.getByRole("button", { name: "캔버스 작업", exact: true })).toBeEnabled();
      if (id === "disclosure") await panel.getByText("공시 근거 펼치기", { exact: true }).click();
      if (id === "waterfall") {
        const value = panel.locator("output").last();
        const before = await value.textContent();
        await panel.getByRole("slider", { name: "자기자본이익률 가정" }).press("ArrowRight");
        await expect(value).not.toHaveText(before ?? "");
      }
      await expect(specimen(panel, id, marker)).toBeVisible();
      await expect(panel.getByRole("alert")).toHaveCount(0);
      await panel.screenshot({ path: join(evidence, `${id}.png`), animations: "disabled" });
    });
  }
});
