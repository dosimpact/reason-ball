import { expect, test } from '@playwright/test';

const removedRoute = '/index-dcf-visualizer';

test('the former Index DCF URL returns 404', async ({ page }) => {
  const response = await page.goto(removedRoute);
  expect(response?.status()).toBe(404);
});

test('the sidebar has no link to the former Index DCF URL', async ({ page, isMobile }) => {
  await page.goto('/');
  if (isMobile) await page.getByRole('button', { name: 'Toggle Sidebar' }).click();

  await expect(page.getByRole('link', { name: '리서치 캔버스', exact: true })).toBeVisible();
  await expect(page.locator(`a[href="${removedRoute}"]`)).toHaveCount(0);
});
