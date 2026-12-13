import { expect, test } from '@playwright/test';
import { mockUnifiedChat } from './unified-chat-fixture';

test('streams a LangGraph assistant response in chat', async ({ page }) => {
  const langGraphRequests: string[] = [];
  page.on('request', (request) => {
    const url = request.url();

    if (url.includes('/threads') || url.includes('/api/langgraph')) {
      langGraphRequests.push(url);
    }
  });

  await mockUnifiedChat(page, {
    development: true,
    reply: { event: 'values', data: { messages: [{ type: 'ai', id: 'reply', content: 'ok' }] } },
  });
  await page.goto('/langgraph-dev-chat');

  await page.locator('textarea:visible').first().fill('Say ok');
  await page.getByRole('button', { name: /^(Send|Send message)$/ }).click();

  await expect(page.locator('.openui-agent-thread-message-user__content').filter({ hasText: 'Say ok' })).toBeVisible();
  await expect(page.getByText(/^ok$/i)).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText('An internal error occurred')).toHaveCount(0);
  expect(langGraphRequests).toEqual(
    expect.arrayContaining([
      expect.stringContaining('/api/langgraph-runtime/threads'),
      expect.stringContaining('/runs/stream'),
    ]),
  );
  expect(langGraphRequests).not.toEqual(
    expect.arrayContaining([expect.stringContaining('127.0.0.1:2982')]),
  );
});
