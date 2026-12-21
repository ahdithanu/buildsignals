import { defineConfig, devices } from '@playwright/test';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
export default defineConfig({
  testDir:'./investigation-tests',fullyParallel:false,workers:1,retries:0,reporter:'list',
  use:{baseURL:'http://127.0.0.1:8190',acceptDownloads:true,screenshot:'only-on-failure',trace:'retain-on-failure'},
  projects:[{name:'desktop',use:{...devices['Desktop Chrome']}},{name:'mobile',use:{...devices['Pixel 5']}}],
  webServer:[
    {command:`${JSON.stringify(process.env.PYTHON || 'python')} e2e/investigation_backend.py`,cwd:root,url:'http://127.0.0.1:8189/health',reuseExistingServer:false,timeout:120000},
    {command:'npm run dev -- --host 127.0.0.1 --port 8190 --strictPort',cwd:root,env:{VITE_API_BASE_URL:'http://127.0.0.1:8189',VITE_SENTRY_DSN:''},url:'http://127.0.0.1:8190',reuseExistingServer:false,timeout:120000},
  ],
});
