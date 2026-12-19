import { defineConfig } from '@playwright/test';

// REAL model gateway run (costs tokens) — only via scripts/test-real.sh, never part of scripts/test-all.sh.
// Runs against the dev stack (scripts/start.sh → 5124/8124) where SAIG_* is configured server side.
export default defineConfig({
  testDir: './e2e-real',
  timeout: 900_000,
  expect: { timeout: 20_000 },
  workers: 1,
  retries: 0,
  reporter: [['list']],
  outputDir: 'test-results-real',
  use: {
    baseURL: process.env.E2E_BASE || 'http://127.0.0.1:5124',
    channel: 'chrome',
    headless: true,
    acceptDownloads: true,
    locale: 'zh-CN',
    timezoneId: 'Asia/Shanghai',
    trace: 'retain-on-failure',
  },
});
