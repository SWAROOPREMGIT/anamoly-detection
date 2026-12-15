import { defineConfig } from '@playwright/test';

const port = Number(process.env.PLAYWRIGHT_PORT ?? 4176);
const url = 'http://127.0.0.1:' + port;

export default defineConfig({
  testDir: './tests',
  timeout: 45_000,
  expect: { timeout: 8_000 },
  workers: 2,
  reporter: 'list',
  outputDir: '.artifacts/test-results',
  use: { baseURL: url, channel: process.env.PLAYWRIGHT_CHROME_CHANNEL || undefined,
    viewport: { width: 1440, height: 900 }, trace: 'retain-on-failure', screenshot: 'only-on-failure' },
  webServer: { command: 'npm run dev -- --host 127.0.0.1 --strictPort --port ' + port,
    url, reuseExistingServer: true, timeout: 20_000 },
});
