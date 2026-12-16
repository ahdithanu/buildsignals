import { defineConfig, devices } from '@playwright/test';
import base from './playwright.config';

// Reuse the existing synthetic CSV ingestion fixture and external-socket guard.
process.env.RUN_PERMIT_ACTIVITY_MAP_E2E = '1';
process.env.RUN_LIVE_INVESTMENT_AREAS = '1';

export default defineConfig({
  ...base,
  testMatch: ['permit-score.spec.ts', 'investment-areas.spec.ts'],
  retries: 0,
  use: { ...base.use, serviceWorkers: 'block', trace: 'off', video: 'off' },
  projects: [{ name: process.env.CI ? 'ci-chromium' : 'fresh-chrome', use: {
    ...devices['Desktop Chrome'], channel: process.env.CI ? undefined : 'chrome',
    headless: Boolean(process.env.CI),
  } }],
});
