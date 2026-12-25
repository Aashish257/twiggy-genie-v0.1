import { defineConfig, devices } from '@playwright/test'

// The UI audit of Milestone 5, with the real model:
//   python tests/run_browser.py --live --config playwright.audit.config.ts
const chrome = { ...devices['Desktop Chrome'], channel: 'chrome' as const }

export default defineConfig({
  testDir: './e2e',
  testMatch: 'audit.ts',
  outputDir: './node_modules/.tmp/audit',
  workers: 1,
  timeout: 150_000,
  expect: { timeout: 60_000 },
  reporter: 'line',
  use: { baseURL: process.env.WEB_URL },
  projects: [
    { name: 'desktop', use: { ...chrome, viewport: { width: 1366, height: 820 } } },
    { name: 'mobile', use: { ...devices['Pixel 7'], channel: 'chrome' as const } },
  ],
})
