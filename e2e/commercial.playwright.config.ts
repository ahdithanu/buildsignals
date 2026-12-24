import { defineConfig } from '@playwright/test';
import base from './playwright.config';
process.env.RUN_COMMERCIAL_E2E = '1';
process.env.RUN_PASSWORD_RECOVERY_E2E = '1';
export default defineConfig({...base, testMatch:'commercial.spec.ts', retries:0,
 webServer:(Array.isArray(base.webServer)?base.webServer:[]).map(s=>({...s,env:{...s.env,VITE_COMMERCIAL_EVENTS_ENABLED:'true'}}))});
