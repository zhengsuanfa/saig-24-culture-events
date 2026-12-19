import { defineConfig } from '@playwright/test';

// Runs against an already started stack (scripts/start.sh test → 6124/9124).
// Uses the locally installed Google Chrome (channel 'chrome') — no browser download.
export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  expect: { timeout: 15_000 },
  workers: 1,
  retries: 0,
  reporter: [['list'], ['junit', { outputFile: 'test-results/junit.xml' }]],
  use: {
    baseURL: process.env.E2E_BASE || 'http://127.0.0.1:6124',
    channel: 'chrome',
    headless: true,
    acceptDownloads: true,
    locale: 'zh-CN',
    timezoneId: 'Asia/Shanghai',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
});
