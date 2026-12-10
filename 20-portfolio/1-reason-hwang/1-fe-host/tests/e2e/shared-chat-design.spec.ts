import { expect, test, type Page } from '@playwright/test';
import { mockUnifiedChat } from './unified-chat-fixture';

const answer = '공통 디자인 응답';
const markdown = `### ${answer}\n\n**업무 결과**가 유지됩니다.`;

async function mockChat(page: Page, path: string) {
  await mockUnifiedChat(page, { development: path === '/langgraph-dev-chat', reply: {
    event: 'values', data: { messages: [{ type: 'ai', id: 'answer', content: markdown }] },
  } });
}

for (const path of ['/langgraph-dev-chat', '/fastapi-chat', '/deep-agent-chat']) {
  test(`shared chat frame: ${path} preserves its response and reset`, async ({ page }) => {
    await mockChat(page, path);
    await page.goto(path);
    const frame = page.locator('[data-slot="agent-chat-frame"]');
    await expect(frame).toHaveCount(1);
    const input = frame.locator('textarea:visible').first();
    const actions = page.getByRole('navigation', { name: '대화 탐색' });
    const newChat = actions.getByRole('button', { name: '새 대화', exact: true });
    const selector = page.getByRole('combobox', { name: 'LangGraph 에이전트' });
    if (path === '/deep-agent-chat') await expect(selector).toHaveCount(0);
    else await expect(selector).toBeVisible();
    await actions.getByRole('button', { name: '대화 기록 접기' }).click();
    await expect(actions.getByRole('list', { name: '저장된 대화' })).toBeHidden();
    await actions.getByRole('button', { name: '대화 기록 펼치기' }).click();
    await expect(actions.getByRole('list', { name: '저장된 대화' })).toBeVisible();
    await expect(input).toBeVisible();
    await expect(newChat).toBeVisible();
    await input.fill('공통 UI 확인');
    await input.press('Enter');
    await expect(frame.getByRole('heading', { name: answer, exact: true })).toBeVisible();
    await expect(frame.locator('strong').filter({ hasText: '업무 결과' })).toBeVisible();
    await frame.locator('textarea:visible').first().fill('작성 중 초안');
    await newChat.click();
    await expect(frame.getByRole('heading', { name: answer, exact: true })).toHaveCount(0);
    await expect(frame.locator('textarea:visible').first()).toHaveValue('');
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(frame.locator('textarea:visible').first()).toBeVisible();
    const historyToggle = page.getByRole('button', { name: '대화 기록 열기' });
    await historyToggle.click();
    const history = page.getByRole('dialog', { name: '대화 기록' });
    await expect(history.getByRole('button', { name: '새 대화', exact: true })).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(historyToggle).toBeFocused();
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 2)).toBe(true);
  });
}
