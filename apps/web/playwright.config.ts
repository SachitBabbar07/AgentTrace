import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests/e2e',
  fullyParallel: false,
  workers: 1,
  timeout: 30_000,
  use: {
    ...devices['Desktop Chrome'],
    baseURL: process.env.AGENTTRACE_E2E_URL ?? 'http://127.0.0.1:8000',
    viewport: { width: 1440, height: 1000 },
    launchOptions: { executablePath: process.env.AGENTTRACE_E2E_CHROMIUM },
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
});
