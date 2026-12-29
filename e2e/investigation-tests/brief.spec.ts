import { test,expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

test('viewer builds, exports and safely refreshes an evidence-linked brief',async({page},testInfo)=>{
  const fixture=JSON.parse(fs.readFileSync('data/qualification/investigation-brief-local/browser-fixture.json','utf8'));
  await page.route('**/*',route=>{
    const u=new URL(route.request().url());return ['127.0.0.1','localhost'].includes(u.hostname) ? route.continue() : route.abort();
  });
  await page.goto('/login');
  await page.locator('#email').fill(fixture.email);await page.locator('#password').fill(fixture.password);
  await page.getByRole('button',{name:/sign in/i}).click();await expect(page).toHaveURL('http://127.0.0.1:8190/');
  await page.goto(`/permits/${fixture.permit_id}`);
  const brief=page.getByRole('region',{name:'Investigation brief',exact:true});
  await expect(brief.getByRole('button',{name:'Build investigation brief',exact:true})).toBeVisible();
  await expect(brief.getByRole('button',{name:'Download brief Markdown',exact:true})).toHaveCount(0);
  const responsePromise=page.waitForResponse(r=>r.url().endsWith(`/permits/${fixture.permit_id}/investigation-brief`));
  await brief.getByRole('button',{name:'Build investigation brief',exact:true}).click();
  const response=await responsePromise;expect(response.status()).toBe(200);expect(response.headers()['cache-control']).toBe('no-store');const body=await response.json();
  expect(body.observation.changed_fields).toEqual(['updated']);
  await expect(brief.getByText('Only the source updated field changed; this does not establish project progress.',{exact:true})).toBeVisible();
  await expect(brief.getByText(/91% company-match confidence/)).toBeVisible();
  await expect(brief.getByRole('heading',{name:/Research hypotheses/})).toBeVisible();
  await expect(brief.getByText(/historical/i).first()).toBeVisible();
  const downloadPromise=page.waitForEvent('download');await brief.getByRole('button',{name:'Download brief Markdown',exact:true}).click();
  const download=await downloadPromise;const filename=await download.path();expect(filename).toBeTruthy();const markdown=fs.readFileSync(filename!,'utf8');
  expect(markdown).toContain(body.evidence_fingerprint);expect(markdown).toContain(fixture.permit_id);expect(markdown).toContain('100 Local Test Way');expect(markdown).toContain(fixture.raw_id);expect(markdown).toContain(fixture.previous_raw_id);expect(markdown).toContain('Publisher currentness is unknown');expect(markdown).toContain('unassessed');await download.saveAs(testInfo.outputPath('investigation-brief.md'));
  const routePattern=`**/ingestion/permits/${fixture.permit_id}/investigation-brief`;
  await page.route(routePattern,route=>route.fulfill({status:503,contentType:'application/json',body:'{"detail":"Synthetic temporary failure"}'}),{times:1});
  await brief.getByRole('button',{name:'Refresh investigation brief',exact:true}).click();await expect(brief.getByRole('alert')).toBeVisible();await expect(brief.getByRole('button',{name:'Download brief Markdown',exact:true})).toHaveCount(0);
  await brief.getByRole('button',{name:'Retry brief',exact:true}).click();await expect(brief.getByRole('button',{name:'Download brief Markdown',exact:true})).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
  await brief.getByRole('heading',{name:'Investigation brief',exact:true}).scrollIntoViewIfNeeded();await page.screenshot({path:testInfo.outputPath('investigation-brief.png')});
  await page.goto(`/permits/${fixture.foreign_permit_id}`);await expect(page.getByText('Permit details are unavailable.',{exact:true})).toBeVisible();await expect(page.getByRole('button',{name:'Download brief Markdown',exact:true})).toHaveCount(0);
});
