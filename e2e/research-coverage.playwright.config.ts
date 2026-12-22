import { defineConfig, devices } from '@playwright/test';
import base from './playwright.config';

process.env.RUN_RESEARCH_COVERAGE_E2E = '1';
process.env.RUN_LIVE_INVESTMENT_AREAS = '1';

export default defineConfig({
  ...base,
  testMatch: ['research-coverage.spec.ts', 'investment-areas.spec.ts'],
  retries: 0,
  workers: 1,
  use: { ...base.use, serviceWorkers: 'block', trace: 'off', video: 'off' },
  projects: [{ name: process.env.CI ? 'ci-chromium' : 'fresh-chrome', use: {
    ...devices['Desktop Chrome'], channel: process.env.CI ? undefined : 'chrome',
    headless: Boolean(process.env.CI),
  } }],
});
