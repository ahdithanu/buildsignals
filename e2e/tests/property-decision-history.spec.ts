import { test, expect, type Download } from '@playwright/test';
import { readFile } from 'node:fs/promises';
import { registerAndLogin, uniqueEmail, PASSWORD } from './helpers';
test.use({ trace: 'off', video: 'off', screenshot: 'off' });
const apiPort = process.env.E2E_API_PORT || '8000';
const webPort = process.env.E2E_WEB_PORT || '8080';
const apiURL = `http://localhost:${apiPort}`;
async function text(download: Download) { const path = await download.path(); if (!path) throw new Error('Download unavailable'); return readFile(path, 'utf8'); }
for (const width of [1440, 390]) {
  test.describe(`Acquisition decision history ${width}px`, () => {
    test.describe.configure({ retries: 0 });
    test.use({ viewport: { width, height: 900 } });
    test('freezes explicit decisions and exports while later facts and review state change', async ({ page, browser }) => {
      test.setTimeout(120000);
      page.setDefaultTimeout(15000);
      const outsider = await browser.newContext();
      const viewer = await browser.newContext();
      try {
        for (const context of [page.context(), outsider, viewer]) await context.route('**/*', route => {
          const url = new URL(route.request().url());
          return url.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(url.hostname) && [apiPort, webPort].includes(url.port) ? route.continue() : route.abort();
        });
        const registration = page.waitForResponse(r => r.url().endsWith('/auth/register') && r.request().method() === 'POST');
        await registerAndLogin(page, uniqueEmail());
        const registered = await registration; expect(registered.status()).toBe(201);
        const owner = await registered.json(); const auth = { Authorization: `Bearer ${owner.access_token}` };
        const seeded = await page.request.post(`${apiURL}/v1/deals`, { headers: auth, data: { name: `SYNTHETIC preserved decision deal ${width}`, city: 'Columbus', state: 'OH', property_type: 'multifamily', units: 24, asking_price: 1500000 } }); expect(seeded.status()).toBe(201);
        const deal = await seeded.json();
        const assumptions = await page.request.put(`${apiURL}/v1/deals/${deal.id}/assumptions`, { headers: auth, data: { purchase_price: 1500000, closing_costs_pct: .02, renovation_cost: 50000, loan_amount: 1000000, interest_rate: .06, loan_term_years: 30, gross_rental_income: 240000, vacancy_pct: .05, opex_pct: .35, cap_rate_market: .055, exit_cap_rate: .06, hold_period_years: 5, rent_growth_pct: .03 } }); expect(assumptions.status()).toBe(200);
        const dealBefore = await (await page.request.get(`${apiURL}/v1/deals/${deal.id}`, { headers: auth })).json(); expect(dealBefore.outputs.noi).toBeGreaterThan(0); expect(dealBefore.outputs.dscr).toBeGreaterThan(0);
        const address = `SYNTHETIC decision history ${width}`;
        const file = { name: 'SYNTHETIC-decision.csv', mimeType: 'text/csv', buffer: Buffer.from(`address,city,state,county,unit_count,source_name,source_reference,checked_date\r\n${address},Columbus,OH,Franklin,24,SYNTHETIC baseline source,SYNTHETIC page 1,2026-12-25\r\n`) };
        const previewResponse = await page.request.post(`${apiURL}/v1/property-intake/preview`, { headers: auth, multipart: { file } }); expect(previewResponse.status()).toBe(200); const preview = await previewResponse.json();
        const commit = await page.request.post(`${apiURL}/v1/property-intake/commit`, { headers: auth, multipart: { file, preview_fingerprint: preview.preview_fingerprint } }); expect(commit.status()).toBe(200);
        const property = (await (await page.request.get(`${apiURL}/v1/property-intake`, { headers: auth })).json()).items[0];
        await page.goto('/property-review');
        const card = page.getByRole('article', { name: address, exact: true }); await expect(card).toBeVisible();
        const capture = card.getByRole('checkbox', { name: 'Record an explicit acquisition decision', exact: true });
        const basisRead = page.waitForResponse(r => r.url().endsWith(`/property-review/${property.id}/decision-basis`));
        await capture.check(); expect((await basisRead).status()).toBe(200);
        await expect(card.getByRole('button', { name: 'Save property', exact: true })).toBeEnabled();
        await card.getByRole('combobox', { name: 'Acquisition decision (optional)', exact: true }).selectOption('monitor');
        await card.getByRole('textbox', { name: 'Decision rationale', exact: true }).fill('SYNTHETIC verify ownership before pursuing');
        await card.getByRole('textbox', { name: 'Investment thesis (optional)', exact: true }).fill('SYNTHETIC thesis requiring source verification');
        await card.getByRole('checkbox', { name: 'evidence gap', exact: true }).check();
        const saved = page.waitForResponse(r => r.url().endsWith(`/property-review/${property.id}`) && r.request().method() === 'PUT'); await card.getByRole('button', { name: 'Save property', exact: true }).click(); expect((await saved).status()).toBe(200);
        await expect(card).toContainText('Review status: Saved');
        await card.getByRole('button', { name: 'Load decision history', exact: true }).click();
        const firstItem = card.getByRole('listitem', { name: 'Decision version 1', exact: true }); await expect(firstItem).toBeVisible();
        await expect(firstItem).toContainText('Acquisition decision: monitor'); await expect(firstItem).toContainText('SYNTHETIC verify ownership before pursuing');
        let history = await (await page.request.get(`${apiURL}/v1/property-review/${property.id}/history`, { headers: auth })).json(); expect(history.items).toHaveLength(1); const first = history.items[0]; expect(first.capture_basis).toBe('displayed_basis_confirmed');
        const originalDownload = page.waitForEvent('download'); await firstItem.getByRole('button', { name: 'Export decision 1 JSON', exact: true }).click(); const firstJSON = await originalDownload; const originalBytes = await text(firstJSON); await firstJSON.saveAs(test.info().outputPath(`SYNTHETIC-decision-original-${width}.json`));
        const mdDownload = page.waitForEvent('download'); await firstItem.getByRole('button', { name: 'Export decision 1 Markdown', exact: true }).click(); const firstMD = await mdDownload; const originalMarkdown = await text(firstMD); await firstMD.saveAs(test.info().outputPath(`SYNTHETIC-decision-original-${width}.md`)); expect(originalMarkdown).toContain('SYNTHETIC');
        const refreshBasis = page.waitForResponse(r => r.url().endsWith(`/property-review/${property.id}/decision-basis`)); await card.getByRole('button', { name: 'Refresh decision evidence (preserve draft)', exact: true }).click(); expect((await refreshBasis).status()).toBe(200);
        await expect(card.getByRole('button', { name: 'Follow up', exact: true })).toBeEnabled();
        await card.getByRole('textbox', { name: 'Decision rationale', exact: true }).fill('SYNTHETIC draft survives stale evidence');
        // Explicit concurrent change after the old basis has rendered; no browser storage tokens are read.
        const conflicting = await page.request.post(`${apiURL}/v1/property-evidence/${property.id}/claims`, { headers: auth, data: { fact_key: 'unit_count', value: 30, source_name: 'SYNTHETIC competing source', source_reference: 'SYNTHETIC page 2', checked_date: '2026-12-25', as_of_date: '2026-01-01', property_match: 'unconfirmed' } }); expect(conflicting.status()).toBe(201);
        const stale = page.waitForResponse(r => r.url().endsWith(`/property-review/${property.id}`) && r.request().method() === 'PUT'); await card.getByRole('button', { name: 'Follow up', exact: true }).click(); expect((await stale).status()).toBe(409);
        await expect(card.getByRole('alert')).toContainText('draft is preserved'); await expect(card.getByRole('textbox', { name: 'Decision rationale', exact: true })).toHaveValue('SYNTHETIC draft survives stale evidence');
        history = await (await page.request.get(`${apiURL}/v1/property-review/${property.id}/history`, { headers: auth })).json(); expect(history.items).toHaveLength(1);
        const correctionBasis = page.waitForResponse(r => r.url().endsWith(`/property-review/${property.id}/decision-basis`)); await firstItem.getByRole('button', { name: 'Correct decision 1', exact: true }).click(); expect((await correctionBasis).status()).toBe(200);
        await expect(card.getByRole('button', { name: 'Dismiss property', exact: true })).toBeEnabled();
        await card.getByRole('combobox', { name: 'Acquisition decision (optional)', exact: true }).selectOption('reject'); await card.getByRole('textbox', { name: 'Decision rationale', exact: true }).fill('SYNTHETIC competing source needs diligence'); await card.getByRole('checkbox', { name: 'conflicting evidence', exact: true }).check();
        const corrected = page.waitForResponse(r => r.url().endsWith(`/property-review/${property.id}`) && r.request().method() === 'PUT'); await card.getByRole('button', { name: 'Dismiss property', exact: true }).click(); expect((await corrected).status()).toBe(200);
        await expect(card.getByRole('listitem', { name: 'Decision version 2', exact: true })).toContainText('Acquisition decision: reject');
        history = await (await page.request.get(`${apiURL}/v1/property-review/${property.id}/history`, { headers: auth })).json(); expect(history.items).toHaveLength(2); expect(history.items[0].supersedes_event_id).toBe(first.id); expect(history.items.find((item: { id: string }) => item.id === first.id).snapshot_sha256).toBe(first.snapshot_sha256);
        const repeatedDownload = page.waitForEvent('download'); await firstItem.getByRole('button', { name: 'Export decision 1 JSON', exact: true }).click(); expect(await text(await repeatedDownload)).toBe(originalBytes);
        const repeatedMD = page.waitForEvent('download'); await firstItem.getByRole('button', { name: 'Export decision 1 Markdown', exact: true }).click(); expect(await text(await repeatedMD)).toBe(originalMarkdown);
        const stranger = await outsider.request.post(`${apiURL}/v1/auth/register`, { data: { email: uniqueEmail(), password: PASSWORD, full_name: 'SYNTHETIC outsider' } }); expect(stranger.status()).toBe(201); const strangerToken = (await stranger.json()).access_token; const strangerAuth = { Authorization: `Bearer ${strangerToken}` };
        expect((await outsider.request.get(`${apiURL}/v1/property-review/${property.id}/history`, { headers: strangerAuth })).status()).toBe(404); expect((await outsider.request.get(`${apiURL}/v1/property-review/${property.id}/history/${first.id}/export?format=json`, { headers: strangerAuth })).status()).toBe(404);
        const viewerEmail = uniqueEmail(); const viewerResponse = await viewer.request.post(`${apiURL}/v1/auth/register`, { data: { email: viewerEmail, password: PASSWORD, full_name: 'SYNTHETIC viewer' } }); expect(viewerResponse.status()).toBe(201); const viewerToken = (await viewerResponse.json()).access_token;
        expect((await page.request.post(`${apiURL}/v1/organizations/${owner.organization_id}/members`, { headers: auth, data: { email: viewerEmail, role: 'viewer' } })).status()).toBe(201);
        const switched = await viewer.request.post(`${apiURL}/v1/auth/switch-org`, { headers: { Authorization: `Bearer ${viewerToken}` }, data: { organization_id: owner.organization_id } }); expect(switched.status()).toBe(200); const viewerAuth = { Authorization: `Bearer ${(await switched.json()).access_token}` };
        expect((await viewer.request.get(`${apiURL}/v1/property-review/${property.id}/history`, { headers: viewerAuth })).status()).toBe(200); expect((await viewer.request.put(`${apiURL}/v1/property-review/${property.id}`, { headers: viewerAuth, data: { status: 'saved', expected_version: 2 } })).status()).toBe(403);
        expect(await (await page.request.get(`${apiURL}/v1/deals/${deal.id}`, { headers: auth })).json()).toEqual(dealBefore);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
        await page.screenshot({ path: test.info().outputPath(`SYNTHETIC-decision-history-${width}.png`), fullPage: true });
      } finally { await Promise.allSettled([outsider.close(), viewer.close()]); }
    });
  });
}
