import { test, expect } from '@playwright/test';

test('Retired demos return 404 and the OpenUI landing links to reference pages', async ({ page }) => {
  await page.goto('/open-ui');
  await expect(page.getByRole('link', { name: /SEC 공시 분석/ })).toHaveCount(0);
  await expect(page.getByRole('link', { name: /전체 컴포넌트 카탈로그/ })).toHaveAttribute('href', '/open-ui/catalog');
  await expect(page.getByRole('link', { name: /조합·도구 갤러리/ })).toHaveAttribute('href', '/open-ui/gallery');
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
