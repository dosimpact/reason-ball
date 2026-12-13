import { test, expect } from '@playwright/test';

test('OpenUI opens the catalog directly and retired demos return 404', async ({ page }) => {
  await page.goto('/open-ui');
  await expect(page).toHaveURL(/\/open-ui\/catalog$/);
  await expect(page.getByRole('heading', { name: 'Library Explorer' })).toBeVisible();
  await expect(page.getByRole('navigation', { name: '페이지와 테마' })).toHaveCount(0);
  await page.goto('/open-ui/gallery');
  await expect(page.getByRole('link', { name: 'OpenUI', exact: true })).toHaveAttribute('href', '/open-ui/catalog');
  const retiredRoutes = ['/a2ui/sec', '/open-ui/sec', '/open-ui/dynamic', '/open-ui/fixed'];
  for (const path of retiredRoutes) {
    await expect(page.locator(`a[href="${path}"]`)).toHaveCount(0);
  }
  for (const path of retiredRoutes) {
    const response = await page.goto(path);
    expect(response?.status()).toBe(404);
  }
});

test('Catalog search, state, edit and reset', async ({ page }) => {
  await page.goto('/open-ui/catalog');
  await page.getByRole('searchbox', { name: '항목 검색' }).fill('Select');
  await page.getByRole('link', { name: 'Select 2', exact: true }).click();
  await page.getByRole('combobox', { name: '도시', exact: true }).click();
  await page.getByRole('option', { name: '부산', exact: true }).click();
  await expect(page.getByText('선택: 부산', { exact: true })).toBeVisible();
  await page.getByRole('region', { name: '문자열 옵션' }).getByText('OpenUI Lang 코드').click();
  await page.getByRole('textbox', { name: 'Select 문자열 옵션 코드', exact: true }).fill('root = Col([Text("카탈로그 편집 확인")]);');
  await page.getByRole('button', { name: '코드 적용', exact: true }).first().click();
  await expect(page.getByText('카탈로그 편집 확인', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: '초기화', exact: true }).first().click();
  await expect(page.getByRole('combobox', { name: '도시', exact: true }).getByText('서울', { exact: true })).toBeVisible();
});

test('Colors keeps the Research Canvas theme separate from OpenUI series', async ({ page, context }) => {
  await context.request.post('/api/auth/guest', { maxRedirects: 0 });
  await page.emulateMedia({ colorScheme: 'light' });
  await page.goto('/research-canvas');
  await expect(page.getByRole('navigation', { name: '리서치 캔버스 메뉴' })).toBeVisible();
  const host = () => page.locator('html').evaluate(element => {
    const style = getComputedStyle(element);
    return ['--background', '--sidebar', '--primary', '--chart-1'].map(name => style.getPropertyValue(name).trim());
  });
  const initial = await host();
  // Next can serialize OKLCH as Lab. Compare the rendered channels instead.
  const delta = await page.evaluate(colors => {
    const ctx = document.createElement('canvas').getContext('2d')!;
    function rgb(value: string) {
      ctx.fillStyle = value;
      ctx.fillRect(0, 0, 1, 1);
      return ctx.getImageData(0, 0, 1, 1).data;
    }
    const expected = ['oklch(1 0 0)', 'oklch(0.985 0 0)', 'oklch(0.488 0.243 264.376)', '#1d60ce'];
    return Math.max(...expected.flatMap((value, index) => {
      const actual = rgb(colors[index]);
      return Array.from(rgb(value), (channel, i) => Math.abs(channel - actual[i]));
    }));
  }, initial);
  expect(delta).toBeLessThanOrEqual(1);
  await page.goto('/open-ui/catalog');
  await page.getByRole('button', { name: 'Colors', exact: true }).click();
  const series = page.getByRole('button', { name: 'chart1 HEX 복사' });
  await expect(series).toHaveText(/^#[0-9A-F]{6}$/);
  const light = await series.innerText();
  expect(light.toLowerCase()).not.toBe(initial[3]);
  expect(await host()).toEqual(initial);
  await page.getByRole('button', { name: '다크 모드로 전환' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await expect(page).toHaveURL(/catalog#colors$/);
  await expect(series).toHaveText(/^#[0-9A-F]{6}$/);
  await expect(series).not.toHaveText(light);
  await page.getByRole('button', { name: /^components / }).click();
  await expect(page.getByRole('heading', { name: 'Col', exact: true })).toBeVisible();
});
