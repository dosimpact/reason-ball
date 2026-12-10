import { test, expect } from '@playwright/test';
import { mockUnifiedChat } from './unified-chat-fixture';

test('one theme controls the host, OpenUI and catalog across reloads', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'light' });
  await mockUnifiedChat(page, { reply: { event: "values", data: {
    messages: [{ type: "ai", id: "theme", content: "일반 채팅 테마 확인" }],
    presentation: { id: "theme", program: 'root = Col([Title("테마 테스트", "lg"), Card([Text("동일한 테마의 답변")])])' },
  } } });
  await page.goto('/deep-agent-chat');
  await page.getByText("기업 · 공시 찾기", { exact: true }).click();
  await page.getByRole('button', { name: 'AAPL 기업 찾기', exact: true }).click();
  await expect(page.getByRole('heading', { name: '테마 테스트' })).toBeVisible();
  await page.getByRole('button', { name: '다크 모드로 전환' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await expect(page.locator('html')).toHaveAttribute('data-openui-theme', 'dark');
  const dark = await page.getByText("동일한 테마의 답변", { exact: true }).evaluate(element => ({
    host: getComputedStyle(document.body).backgroundColor,
    openui: getComputedStyle(document.body).getPropertyValue('--openui-background'),
    ink: getComputedStyle(element).getPropertyValue('--iui-ink'),
    hostInk: getComputedStyle(document.documentElement).getPropertyValue('--foreground'),
  }));
  expect(dark.ink).toBe(dark.hostInk);
  await page.reload();
  await expect(page.getByRole('button', { name: '라이트 모드로 전환' })).toBeVisible();
  await page.getByRole('button', { name: '라이트 모드로 전환' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  expect(await page.evaluate(() => getComputedStyle(document.body).backgroundColor)).not.toBe(dark.host);
  expect(await page.evaluate(() => getComputedStyle(document.body).getPropertyValue('--openui-background'))).not.toBe(dark.openui);
  await page.emulateMedia({ colorScheme: 'dark' });
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await page.goto('/open-ui/catalog');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
  await page.getByRole('button', { name: '다크 모드로 전환' }).click();
  await expect(page.locator('html')).toHaveClass(/dark/);
});

test('first visit follows system preference', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'dark' });
  await page.goto('/');
  await expect(page.locator('html')).toHaveClass(/dark/);
  await expect(page.getByRole('button', { name: '라이트 모드로 전환' })).toBeVisible();
  await page.emulateMedia({ colorScheme: 'light' });
  await expect(page.locator('html')).not.toHaveClass(/dark/);
});
