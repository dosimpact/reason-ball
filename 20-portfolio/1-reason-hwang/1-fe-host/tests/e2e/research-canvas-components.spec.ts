import { expect, test, type Locator } from "@playwright/test";
import { reloadAndOpenSavedCanvas, mockCanvasDrafts } from "./fixtures/research-canvas-drafts";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";
import { indexCanvasProgram } from "../../src/_pages/research-canvas/model/canvas-program";
import { researchCanvasExamples } from "../../src/shared/ui/intelligent-ui/research-canvas-examples";

const samples = [
  ["text-card", "실적 검토"], ["markdown", "분석 메모"], ["disclosure", "예시 발췌"],
  ["stat", "+8.4%"], ["table", "기업 A"], ["line-bar", "svg[aria-label^=bar] path"],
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

test("saves all binding changes from one canvas action through reload", async ({ page }) => {
  const threadId = "023d72c9-7956-4d68-b328-2935bb2bab52";
  const program = [
    "root = Col([scenario])",
    'scenario = Card([Input($draftValue,"장부가치","number"),Text("적용값 " + $bookValue),Text("유지 기간 " + $years),Button("초기화",Action([@Set($draftValue,100),@Set($bookValue,100),@Set($years,3)]))])',
    "$draftValue = 100",
    "$bookValue = 100",
    "$years = 3",
  ].join("\n");
  const { drafts } = await mockCanvasDrafts(page, { initial: {
    ...indexCanvasProgram({ ticker: "", blocks: [] }, program),
    id: "binding-reset", threadId, title: "가정 초기화", conversation: [],
    state: { $draftValue: 140, $bookValue: 140, $years: 7 },
  } });
  const draftValue = page.getByRole("textbox", { name: "장부가치", exact: true });
  const appliedValue = page.getByText(/^적용값 /);
  const years = page.getByText(/^유지 기간 /);

  await page.goto(`/research-canvas?thread=${threadId}`);
  await expect(draftValue).toHaveValue("140");
  await expect(appliedValue).toHaveText("적용값 140");
  await expect(years).toHaveText("유지 기간 7");
  await draftValue.fill("141");
  await expect.poll(() => drafts.get(threadId)?.document.state).toMatchObject({ $draftValue: 141 });
  const editedRevision = drafts.get(threadId)?.revision ?? 0;
  await page.getByRole("button", { name: "초기화", exact: true }).click();

  await expect.poll(() => drafts.get(threadId)?.document.state).toMatchObject({ $draftValue: 100, $bookValue: 100, $years: 3 });
  expect(drafts.get(threadId)?.revision).toBe(editedRevision + 1);
  await expect(draftValue).toHaveValue("100");
  await reloadAndOpenSavedCanvas(page);
  await expect(draftValue).toHaveValue("100");
  await expect(appliedValue).toHaveText("적용값 100");
  await expect(years).toHaveText("유지 기간 3");
});
