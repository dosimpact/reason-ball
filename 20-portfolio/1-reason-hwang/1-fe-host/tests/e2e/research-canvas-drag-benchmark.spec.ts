import { expect, test } from "./fixtures/canvas-session";
import { indexCanvasProgram } from "../../src/_pages/research-canvas/model/canvas-program";
import { mockCanvasDrafts } from "./fixtures/research-canvas-drafts";

type Counters = {
  commits: number;
  scans: number;
  hits: number;
};

declare global {
  interface Window {
    canvasDragBenchmark: Counters;
  }
}

const threadId = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const moves = 32;
const repetitions = 5;

test("measures pointer moves within an unchanged Research Canvas drop target", async ({ browserName, page }, testInfo) => {
  test.skip(process.env.CANVAS_DRAG_BENCHMARK !== "1", "Opt-in Chromium benchmark");
  test.skip(browserName !== "chromium", "Requires Chrome DevTools Protocol");
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1600, height: 1000 });
  await page.addInitScript(() => {
    const counters = window.canvasDragBenchmark = { commits: 0, scans: 0, hits: 0 };
    Object.defineProperty(window, "__REACT_DEVTOOLS_GLOBAL_HOOK__", {
      value: {
        supportsFiber: true,
        renderers: new Map(),
        inject(renderer: unknown) {
          const id = this.renderers.size + 1;
          this.renderers.set(id, renderer);
          return id;
        },
        onCommitFiberRoot() { counters.commits++; },
        onCommitFiberUnmount() {},
        onPostCommitFiberRoot() {},
      },
    });
    const query = Element.prototype.querySelectorAll;
    Element.prototype.querySelectorAll = function (selector: string) {
      if (selector === "article[data-canvas-block]") counters.scans++;
      return query.call(this, selector);
    };
    const hit = Document.prototype.elementsFromPoint;
    Document.prototype.elementsFromPoint = function (x: number, y: number) {
      counters.hits++;
      return hit.call(this, x, y);
    };
  });
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Performance.enable");
  async function scriptDuration() {
    const { metrics } = await cdp.send("Performance.getMetrics");
    const duration = metrics.find(metric => metric.name === "ScriptDuration")?.value;
    if (duration === undefined) throw new Error("Chromium did not expose ScriptDuration");
    return duration;
  }
  const nextFrame = () => page.evaluate(() => new Promise<number>(resolve => requestAnimationFrame(resolve)));
  const results = [];
  try {
    for (const blockCount of [6, 60]) {
      const cards = Array.from({ length: blockCount }, (_, index) => `card${index}`);
      const program = [
        `root = Col([${cards.join(", ")}])`,
        ...cards.map((card, index) => `${card} = Col([Title("Panel ${index}"), Text("Fixture data for drag benchmark")])`),
      ].join("\n");
      const draft = {
        ...indexCanvasProgram({ ticker: "NVDA", blocks: [] }, program),
        id: "canvas-drag-benchmark", threadId, title: "Drag benchmark", conversation: [],
      };
      const fixture = await mockCanvasDrafts(page, { initial: draft });
      await page.route(`**/api/fastapi-langgraph/threads/${threadId}`, route => route.fulfill({ json: { status: "idle" } }));
      await page.goto(`/research-canvas?thread=${threadId}`);
      const canvas = page.getByRole("region", { name: "분석 캔버스", exact: true });
      const source = canvas.getByRole("article", { name: "Panel 0", exact: true });
      const handle = source.getByRole("button", { name: "Panel 0 이동", exact: true });
      const target = canvas.getByRole("article", { name: "Panel 1", exact: true });
      await expect(canvas.locator("article[data-canvas-block]")).toHaveCount(blockCount);
      await expect(canvas.getByRole("button", { name: "캔버스 작업" })).toBeEnabled();
      await handle.scrollIntoViewIfNeeded();
      expect(await page.evaluate(() => window.canvasDragBenchmark.commits)).toBeGreaterThan(0);

      async function run() {
        const from = await handle.boundingBox();
        const to = await target.boundingBox();
        if (!from || !to) throw new Error("Missing visible drag source or target");
        const x = to.x + to.width / 2;
        const y = to.y + Math.min(53, to.height / 2);
        await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2);
        await page.mouse.down();
        try {
          await page.mouse.move(x, y);
          await expect(target).toHaveAttribute("data-drop-position", "inside");
          await nextFrame();
          const start = await page.evaluate(() => ({ ...window.canvasDragBenchmark }));
          const scriptStart = await scriptDuration();
          // These intervals include input dispatch through Playwright.
          const frames = [await nextFrame()];
          for (let index = 0; index < moves; index++) {
            await page.mouse.move(x + index % 8 + 1, y);
            frames.push(await nextFrame());
          }
          const scriptEnd = await scriptDuration();
          const end = await page.evaluate(() => ({ ...window.canvasDragBenchmark }));
          const frameIntervals = frames.slice(1).map((frame, index) => frame - frames[index]);
          await expect(target).toHaveAttribute("data-drop-position", "inside");
          return {
            blockCount, moves,
            commits: end.commits - start.commits,
            scans: end.scans - start.scans,
            hitTests: end.hits - start.hits,
            scriptMs: (scriptEnd - scriptStart) * 1000,
            frameIntervalsMs: frameIntervals,
          };
        } finally {
          await page.keyboard.press("Escape");
          await page.mouse.up();
          await expect(source).not.toHaveAttribute("data-canvas-dragging");
        }
      }
      await run();
      for (let index = 0; index < repetitions; index++) results.push(await run());
      expect(fixture.writes).toHaveLength(0);
      await page.unrouteAll({ behavior: "wait" });
    }
  } finally {
    await cdp.detach();
  }
  const report = JSON.stringify(results, null, 2);
  console.log(JSON.stringify(results.map(({ frameIntervalsMs, ...run }) => ({
    ...run, maxFrameMs: Math.max(...frameIntervalsMs),
  }))));
  await testInfo.attach("canvas-drag-benchmark.json", { body: report, contentType: "application/json" });
});
