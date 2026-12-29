import { defineConfig } from '@playwright/test';
import path from 'node:path';
import base from './playwright.config';

const evidence = path.resolve(process.env.E2E_DECISION_EVIDENCE_DIR || 'test-results/decision-history');
const attempt = process.env.E2E_DECISION_ATTEMPT || '1';
if (!/^[1-9]$/.test(attempt)) throw new Error('Use one fresh bounded decision-history attempt');
export default defineConfig({
  ...base,
  testMatch: [
    '**/pilot-workspace.spec.ts', '**/property-intake.spec.ts', '**/property-buy-box.spec.ts',
    '**/property-evidence.spec.ts', '**/property-review.spec.ts', '**/property-brief.spec.ts',
    '**/property-decision-history.spec.ts',
  ],
  workers: 1,
  retries: 0,
  reporter: [['list'], ['json', { outputFile: path.join(evidence, `attempt-${attempt}.json`) }]],
  outputDir: path.join(evidence, `results-${attempt}`),
  use: { ...base.use, trace: 'off', video: 'off', screenshot: 'off' },
});
