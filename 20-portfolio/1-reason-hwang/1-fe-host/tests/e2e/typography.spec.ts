import { expect, test, type Locator } from '@playwright/test';

async function expectAppFont(element: Locator) {
  await expect(element).toBeVisible();
  const font = await element.evaluate(async node => {
    const family = getComputedStyle(node).fontFamily;
    const faces = await document.fonts.load(`400 16px ${family}`, '한글 English 123');
    return { family, loaded: faces.map(face => face.family.replaceAll('"', '')) };
  });
  expect(font.family).toMatch(/^"?Pretendard Variable"?/);
  expect(font.loaded).toContain('Pretendard Variable');
}

test('canvas, OpenUI and mounted remotes share the app font', async ({ page }) => {
  await page.context().request.post('/api/auth/guest', { maxRedirects: 0 });
  await page.goto('/research-canvas');
  await expectAppFont(page.locator('main h1').first());
  await expectAppFont(page.locator('main textarea').first());
  await page.goto('/open-ui/catalog#components-chart');
  await expectAppFont(page.locator('.iui-chart svg text').first());
  await expect(page.locator('.story-heading code')).not.toHaveCSS('font-family', /Pretendard/);
  for (const name of ['template', 'todo']) {
    await page.goto(`/remotes/${name}`);
    await expectAppFont(page.locator(`.${name}-shell h1`));
    if (name === 'todo') await expectAppFont(page.locator(`.${name}-shell button`).first());
  }
});

test('both financial canvases draw labels with the inherited font', async ({ page }) => {
  await page.addInitScript(() => {
    const draw = CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText = function (...args) {
      const chart = this.canvas.closest<HTMLElement>('[data-testid="financial-chart-canvas"], [data-testid="financial-series-chart-canvas"]');
      if (chart) chart.dataset.drawnFont = this.font;
      return draw.apply(this, args);
    };
  });
  for (const component of ['financialchartplot', 'financialserieschart']) {
    await page.goto(`/open-ui/catalog#components-${component}`);
    const chart = page.locator('[data-drawn-font]').first();
    await expectAppFont(chart);
    await expect(chart).toHaveAttribute('data-drawn-font', /Pretendard Variable/);
  }
});
