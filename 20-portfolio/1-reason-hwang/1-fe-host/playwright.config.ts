import { defineConfig, devices } from '@playwright/test';

const calculationSpec = /index-dcf-calculation\.spec\.ts$/;
const visualizerSpec = /index-dcf-visualizer\.spec\.ts$/;
const secSpec = /sec-intelligent-ui\.spec\.ts$/;
const secLiveUrl = process.env.SEC_LIVE_BASE_URL;
const llmLiveUrl = process.env.LLM_E2E_BASE_URL;
const llmRunId = process.env.LLM_E2E_RUN_ID;
const testServerPort = 32983;
const testServerUrl = `http://127.0.0.1:${testServerPort}`;

if (llmLiveUrl && (!llmRunId || !/^[a-zA-Z0-9][a-zA-Z0-9_-]*$/.test(llmRunId))) {
  throw new Error('Set LLM_E2E_RUN_ID to a unique run identifier using letters, digits, hyphens or underscores.');
}
const llmOutput = `llm-e2e/reports/runs/${llmRunId}`;

export default defineConfig({
  testDir: './tests/e2e',
  timeout: 30_000,
  workers: llmLiveUrl ? 1 : undefined,
  expect: {
    timeout: 10_000,
  },
  outputDir: llmLiveUrl ? `${llmOutput}/cases` : undefined,
  reporter: llmLiveUrl ? [
    ['list'],
    ['html', { open: 'never', outputFolder: `${llmOutput}/playwright-report` }],
    ['json', { outputFile: `${llmOutput}/playwright.json` }],
  ] : [
    ['list'],
    ['html', { open: 'never' }],
    ['json', { outputFile: 'test-results/sec-chat-report.json' }],
  ],
  use: {
    baseURL: secLiveUrl || testServerUrl,
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
  },
  webServer: llmLiveUrl || secLiveUrl ? undefined : [
    { command: 'node tests/e2e/fixtures/canvas-auth.mjs', port: 32987 },
    {
      command: 'node tests/e2e/fixtures/chat-graphs-server.mjs',
      env: { FIXTURE_PORT: '32982' },
      port: 32982,
    },
    ...['template', 'todo'].map((name, index) => ({
      command: `pnpm -C ../2-bff-apps/remotes/${name} dev --host 127.0.0.1`,
      env: { PORT: String(32984 + index), REMOTE_BFF_URL: 'http://127.0.0.1:32980' },
      port: 32984 + index,
    })),
    {
      command: 'node tests/e2e/fixtures/remote-server.mjs',
      env: {
        REMOTES_SERVE_MODE: 'dev',
        REMOTE_TEMPLATE_URL: 'http://127.0.0.1:32984',
        REMOTE_TODO_URL: 'http://127.0.0.1:32985',
      },
      port: 32980,
    },
    {
      command: `pnpm dev --port ${testServerPort}`,
      url: testServerUrl,
      env: {
        NEXT_DIST_DIR: '.next-e2e',
        RESEARCH_CANVAS_SHARES_DB: ".next-e2e/test-shares.sqlite",
        NEXT_PUBLIC_SUPABASE_URL: 'http://127.0.0.1:32987',
        NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: 'test-key',
        LANGGRAPH_RUNTIME_API_URL: 'http://127.0.0.1:32982',
        REMOTE_BFF_URL: 'http://127.0.0.1:32980',
      },
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
  projects: llmLiveUrl ? [{
    name: 'llm-e2e',
    testDir: './llm-e2e/test-assets',
    testMatch: 'research-canvas.spec.ts',
    fullyParallel: true,
    retries: 0,
    use: { ...devices['Desktop Chrome'], viewport: { width: 1580, height: 960 }, baseURL: llmLiveUrl, trace: 'off' },
  }, {
    name: 'graph-rag-e2e',
    testDir: './llm-e2e/test-assets',
    testMatch: 'graph-rag.spec.ts',
    fullyParallel: true,
    retries: 0,
    use: { ...devices['Desktop Chrome'], viewport: { width: 1580, height: 960 }, baseURL: llmLiveUrl, trace: 'off' },
  }] : [
    { name: 'sec-live', testMatch: secSpec, use: { ...devices['Desktop Chrome'] } },
    {
      name: 'calculation',
      testMatch: calculationSpec,
    },
    {
      name: 'chromium',
      testIgnore: [calculationSpec, secSpec],
      use: { ...devices['Desktop Chrome'] },
    },
    {
      name: 'mobile-chromium',
      testMatch: visualizerSpec,
      use: { ...devices['Pixel 5'] },
    },
  ],
});
