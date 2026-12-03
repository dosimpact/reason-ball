import type { Page } from "@playwright/test";

const captureStyle = `
  .research-canvas-shell-active { height: auto !important; overflow: visible !important; }
  .research-canvas-pane, .research-canvas-chat-log { overflow: visible !important; max-height: none !important; }
`;
const maxCaptureHeight = 16_384;

async function settledPageHeight(page: Page): Promise<number> {
  return page.evaluate(async () => {
    let previous = "";
    let stableFrames = 0;
    const deadline = performance.now() + 3_000;
    // Chart and grid ResizeObservers can update positions after the first layout.
    while (stableFrames < 3 && performance.now() < deadline) {
      await new Promise(resolve => requestAnimationFrame(resolve));
      const sizes = Array.from(document.querySelectorAll(
        ".research-canvas-shell, .react-grid-item, [data-canvas-block] svg",
      ), element => {
        const { top, width, height } = element.getBoundingClientRect();
        return [Math.round(top), Math.round(width), Math.round(height)];
      });
      const current = JSON.stringify([document.scrollingElement?.scrollHeight, sizes]);
      stableFrames = current === previous ? stableFrames + 1 : 0;
      previous = current;
    }
    return document.scrollingElement?.scrollHeight ?? window.innerHeight;
  });
}

export async function captureCanvas(page: Page, path: string): Promise<void> {
  const viewport = page.viewportSize();
  const style = await page.addStyleTag({ content: captureStyle });
  try {
    const height = Math.min(maxCaptureHeight, await settledPageHeight(page));
    if (viewport && height > viewport.height) {
      await page.setViewportSize({ ...viewport, height });
      await settledPageHeight(page);
    }
    await page.screenshot({ path, fullPage: true, animations: "disabled", timeout: 15_000 });
  } finally {
    try {
      await style.evaluate(element => { element.parentNode?.removeChild(element); });
    } finally {
      if (viewport && page.viewportSize()?.height !== viewport.height) await page.setViewportSize(viewport);
    }
  }
}
