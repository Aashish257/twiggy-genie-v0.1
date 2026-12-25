import { defineConfig, devices } from '@playwright/test'

// Started by tests/run_browser.py, which sets WEB_URL, MODEL_URL and LIVE.
const live = !!process.env.LIVE
const chrome = { channel: 'chrome' as const }

export default defineConfig({
  testDir: './e2e',
  testMatch: live ? 'live.spec.ts' : ['app.spec.ts', 'layout.spec.ts'],
  outputDir: process.env.E2E_OUTPUT ?? './node_modules/.tmp/e2e',
  fullyParallel: true,
  // The real model answers one request at a time.
  workers: live ? 2 : 10,
  retries: 0,
  timeout: live ? 150_000 : 45_000,
  expect: { timeout: live ? 60_000 : 8_000 },
  reporter: 'line',
  use: { baseURL: process.env.WEB_URL, screenshot: 'only-on-failure' },
  projects: [
    {
      name: 'desktop',
      use: { ...devices['Desktop Chrome'], ...chrome, viewport: { width: 1366, height: 820 } },
    },
    { name: 'mobile', use: { ...devices['Pixel 7'], ...chrome } },
  ],
})
