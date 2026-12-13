import { test, expect } from '@playwright/test';

test.beforeEach(async ({ page, request }) => {
  // Refuse to execute collection scenarios against a real BFF.
  const fixture = await request.get('/api/remote-proxy/__calls');
  expect(fixture.ok(), 'Start tests/e2e/fixtures/sec-collector-server.mjs upstream').toBeTruthy();
  expect(Array.isArray(await fixture.json())).toBeTruthy();
  await page.goto('/sec-collector');
});

test('collector totals and metric hints distinguish the target and global filing scopes', async ({ page }) => {
  const overview = page.getByRole('region', { name: '수집 현황' });
  const tooltip = page.getByRole('tooltip');
  const metrics = [
    ['전체 기업', '13', '저장된 전체 기업'],
    ['티커 보유 기업', '12', '공백만으로'],
    ['수집 대상 공시', '15', '메타데이터가 저장된'],
    ['수집 대상 중 원문 보유 공시', '13', '비어 있지 않은 원문'],
  ];
  for (const [label, value, hint] of metrics) {
    const help = overview.getByRole('button', { name: `${label} 집계 기준`, exact: true });
    await expect(help.locator('../..').getByText(value, { exact: true })).toBeVisible();
    await help.hover();
    await expect(tooltip).toContainText(hint);
    if (label.startsWith('수집 대상')) {
      await expect(tooltip).toContainText('10-K, 10-K/A, 10-Q, 10-Q/A, 8-K, 8-K/A');
    }
    await help.press('Escape');
    await expect(tooltip).toBeHidden();
  }
  const breakdown = page.getByRole('group', { name: '전체 공시 양식별 통계' });
  await breakdown.getByText('전체 공시 양식별 통계', { exact: true }).click();
  await expect(breakdown.getByText('S-1: 메타데이터 1 / 원문 보유 1', { exact: true })).toBeVisible();
  await expect(breakdown.getByText('8-K: 메타데이터 2 / 원문 보유 1', { exact: true })).toBeVisible();
});

test.describe('collector hints on a touch screen', () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 844 } });

  test('a hint opens on tap and closes on a second tap or outside tap', async ({ page }) => {
    const help = page.getByRole('button', { name: '수집 대상 공시 집계 기준', exact: true });
    const tooltip = page.getByRole('tooltip');
    await help.tap();
    await expect(tooltip).toContainText('메타데이터가 저장된');
    await help.tap();
    await expect(tooltip).toBeHidden();
    await help.tap();
    await expect(tooltip).toBeVisible();
    await page.getByRole('heading', { name: 'SEC 수집 관리', exact: true }).tap();
    await expect(tooltip).toBeHidden();
  });
});

test('company collection coverage distinguishes eligible filings, stored originals and empty targets', async ({ page }) => {
  const table = page.getByRole('table', { name: '기업 및 공시 목록', exact: true });
  await expect(table.getByRole('columnheader', { name: '수집 대상 현황', exact: true })).toBeVisible();
  await expect(table.getByRole('cell', { name: 'AAPL 수집 공시 전체', exact: true })).toHaveText('15');
  await expect(table.getByRole('cell', { name: 'AAPL 양식별 수집', exact: true }).getByRole('listitem').filter({ hasText: 'S-1' })).toHaveText('S-1 1');

  const apple = table.getByRole('cell', { name: 'AAPL 수집 대상 현황', exact: true });
  await expect(apple.getByRole('term')).toHaveText(['수집 대상 공시', '수집 대상 중 원문 보유 공시', '원문 보유율']);
  await expect(apple.getByRole('definition')).toHaveText(['14', '12', '85.7%']);

  const microsoft = table.getByRole('cell', { name: 'MSFT 수집 대상 현황', exact: true });
  await expect(microsoft.getByRole('definition')).toHaveText(['1', '1', '100%']);

  const empty = table.getByRole('cell', { name: 'TEST7 수집 대상 현황', exact: true });
  await expect(empty.getByRole('definition')).toHaveText(['0', '0', '—']);
});

test('company search hides stale rows after 503 and retries the same query', async ({ page }) => {
  const table = page.getByRole('table', { name: '기업 및 공시 목록' });
  const apple = table.getByRole('checkbox', { name: '일괄 수집 대상 AAPL' });
  const microsoft = table.getByRole('checkbox', { name: '일괄 수집 대상 MSFT' });
  await expect(apple).toBeVisible();
  await expect(microsoft).toBeVisible();

  const companySearch = (url: URL) => url.pathname === '/api/remote-proxy/api/sec/companies'
    && url.searchParams.get('q') === 'aapl' && url.searchParams.get('page') === '1';
  await page.route(companySearch, route => route.fulfill({
    status: 503, json: { message: 'Fixture company failure' },
  }), { times: 1 });
  await page.getByPlaceholder('티커 또는 기업명').fill('  aapl  ');
  await page.getByRole('button', { name: '검색', exact: true }).click();
  await expect(table.getByText('기업 조회에 실패했습니다.')).toBeVisible();
  await expect(apple).toHaveCount(0);
  await expect(microsoft).toHaveCount(0);

  const retry = page.waitForResponse(response => companySearch(new URL(response.url())));
  await page.getByRole('button', { name: '기업 조회 재시도' }).click();
  expect((await retry).status()).toBe(200);
  await expect(apple).toBeVisible();
  await expect(microsoft).toHaveCount(0);
  await page.getByRole('button', { name: '검색 초기화' }).click();
  await expect(microsoft).toBeVisible();
});

test('company paging, selected scope and refresh', async ({ page }) => {
  const companies = page.locator('section').filter({ has: page.getByRole('heading', { name: '기업 및 공시', exact: true }) });
  await companies.getByRole('button', { name: '다음', exact: true }).click();
  await expect(companies.getByText('TEST9', { exact: true })).toBeVisible();
  await expect(companies.getByRole('cell', { name: 'TEST8 수집 공시 전체', exact: true })).toHaveText('0');
  await expect(companies.getByRole('cell', { name: 'TEST8 수집 대상 현황', exact: true })).toHaveText('집계 미제공');
  await companies.getByRole('button', { name: '이전', exact: true }).click();
  const selection = page.getByRole('checkbox', { name: '일괄 수집 대상 AAPL', exact: true });
  const appleFilings = page.getByRole('table', { name: 'Apple Inc. 공시', exact: true });
  const microsoftFilings = page.getByRole('table', { name: 'Microsoft Corporation 공시', exact: true });
  await selection.check();
  await page.getByRole('button', { name: 'Apple Inc. (AAPL) 공시 펼치기', exact: true }).click();
  await expect(appleFilings).toContainText('0000320193-26-000100');
  await expect(companies.getByRole('cell', { name: 'AAPL 수집 대상 현황', exact: true })).toContainText('85.7%');
  await page.getByRole('button', { name: '새로고침', exact: true }).click();
  await expect(selection).toBeChecked();
  await page.getByRole('button', { name: 'Microsoft Corporation (MSFT) 공시 펼치기', exact: true }).click();
  await expect(microsoftFilings).toContainText('0000789019-26-000100');
  await expect(appleFilings).toHaveCount(0);
  await page.getByRole('button', { name: 'Microsoft Corporation (MSFT) 공시 접기', exact: true }).click();
  await expect(microsoftFilings).toHaveCount(0);
});

test('selected SSE distinguishes partial, terminal error and missing terminal', async ({ page }) => {
  await page.getByText('일괄 수집 작업', { exact: true }).click();
  for (const [ticker, label] of [['PARTIAL', '일부 실패'], ['ERROR', '오류'], ['INCOMPLETE', '연결 중단']]) {
    await page.getByRole('textbox', { name: '추가 티커', exact: true }).fill(ticker);
    await page.getByRole('button', { name: '선택 기업 수집 준비' }).click();
    await page.getByRole('checkbox', { name: '수집 대상과 기간을 확인했습니다.' }).check();
    await page.getByRole('button', { name: '수집 시작', exact: true }).click();
    await page.getByRole('button', { name: '디버깅 패널 열기' }).click();
    const history = page.getByRole('region', { name: '현재 세션 실행 기록' });
    await expect(history.getByRole('listitem').first()).toContainText(label);
    await page.keyboard.press('Escape');
    await expect(page.getByRole('button', { name: '기업 목록 동기화' })).toBeEnabled();
  }
});

test('confirmed bulk uses fixture only and completes split SSE', async ({ page }) => {
  await page.getByText('일괄 수집 작업', { exact: true }).click();
  await expect(page.getByRole('spinbutton', { name: '조회 기간(년)' })).toHaveValue('20');
  await page.getByRole('button', { name: '전체 기업 수집 준비' }).click();
  await expect(page.getByRole('button', { name: '수집 시작', exact: true })).toBeDisabled();
  await page.getByRole('checkbox', { name: '수집 대상과 기간을 확인했습니다.' }).check();
  await page.getByRole('button', { name: '수집 시작', exact: true }).click();
  await page.getByRole('button', { name: '디버깅 패널 열기' }).click();
  const history = page.getByRole('region', { name: '현재 세션 실행 기록' });
  await expect(history.getByRole('listitem').first()).toContainText('완료');
  await expect(history.getByRole('listitem').first()).toContainText('completed');
});

test('API Testing sends invalid schema unchanged and renders raw HTML as text', async ({ page, request }) => {
  await page.getByRole('tab', { name: 'API Testing', exact: true }).click();
  await page.getByRole('combobox', { name: 'API 프리셋' }).selectOption('selected-sync');
  await page.getByRole('textbox', { name: 'JSON Body' }).fill('{"tickers":["AAPL"],"years":"invalid","downloadDocuments":false}');
  await page.getByRole('button', { name: 'Send 요청 보내기' }).click();
  await expect(page.getByText('HTTP 400 Bad Request', { exact: true })).toBeVisible();
  const calls = await request.get('/api/remote-proxy/__calls').then(response => response.json());
  expect(calls.filter((call: { path: string }) => call.path === '/api/sec/company-filing-sync-jobs').at(-1).body.years).toBe('invalid');
  await page.getByRole('textbox', { name: 'JSON Body' }).fill('{invalid-json');
  await expect(page.getByRole('button', { name: 'Send 요청 보내기' })).toBeDisabled();
  await page.getByRole('combobox', { name: 'API 프리셋' }).selectOption('content');
  await page.getByRole('textbox', { name: '경로 CIK' }).fill('0000320193');
  await page.getByRole('textbox', { name: '경로 접수번호' }).fill('0000320193-26-000100');
  await page.getByRole('button', { name: 'Send 요청 보내기' }).click();
  await expect(page.getByText('HTTP 200 OK', { exact: true })).toBeVisible();
  await expect(page.getByRole('tabpanel', { name: 'API Testing' })).toContainText('<script>window.__secRawExecuted=true</script>');
  expect(await page.evaluate(() => '__secRawExecuted' in window)).toBe(false);
});

test('API Testing stream persists across tabs and shares execution lock', async ({ page }) => {
  await page.getByRole('tab', { name: 'API Testing', exact: true }).click();
  await page.getByRole('combobox', { name: 'API 프리셋' }).selectOption('selected-sync');
  await page.getByRole('textbox', { name: 'JSON Body' }).fill('{"tickers":["SLOW"],"years":1,"downloadDocuments":false}');
  await page.getByRole('button', { name: 'Send 요청 보내기' }).click();
  await expect(page.getByText(/started/).first()).toBeVisible();
  await page.getByRole('tab', { name: '수집 관리', exact: true }).click();
  await expect(page.getByRole('button', { name: '기업 목록 동기화' })).toBeDisabled();
  await page.getByRole('tab', { name: 'API Testing', exact: true }).click();
  await expect(page.getByText(/started/).first()).toBeVisible();
  await page.getByRole('button', { name: '요청 연결 중단', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Send 요청 보내기' })).toBeEnabled();
  await expect(page.getByRole('tabpanel', { name: 'API Testing' })).toContainText('HTTP 200 OK');
  await page.getByRole('tab', { name: '수집 관리', exact: true }).click();
  await expect(page.getByRole('button', { name: '기업 목록 동기화' })).toBeEnabled();
});
