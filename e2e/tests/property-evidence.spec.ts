import { test, expect, type Download } from '@playwright/test';
import { registerAndLogin, uniqueEmail, PASSWORD } from './helpers';

const apiURL = `http://localhost:${process.env.E2E_API_PORT || 8000}`;
async function downloadedJSON(download: Download) {
  const stream = await download.createReadStream();
  if (!stream) throw new Error('Expected an evidence snapshot download');
  const chunks: Buffer[] = [];
  for await (const chunk of stream) chunks.push(Buffer.from(chunk));
  return JSON.parse(Buffer.concat(chunks).toString('utf8'));
}
for (const width of [1440, 390]) {
  test.describe(`Unified property evidence ${width}px`, () => {
    test.use({ viewport: { width, height: 900 } });
    test('retains sources, exposes conflicts and missing facts without changing underwriting', async ({ page, browser }) => {
      test.setTimeout(90_000);
      const outsiderContext = await browser.newContext();
      const viewerContext = await browser.newContext();
      try {
        for (const context of [page.context(), outsiderContext, viewerContext]) {
          await context.route('**/*', route => ['localhost', '127.0.0.1'].includes(new URL(route.request().url()).hostname) ? route.continue() : route.abort());
        }
        const registration = page.waitForResponse(r => r.url().endsWith('/auth/register') && r.request().method() === 'POST');
        await registerAndLogin(page, uniqueEmail());
        const owner = await (await registration).json();
        const auth = { Authorization: `Bearer ${owner.access_token}` };
        const dealResponse = await page.request.post(`${apiURL}/v1/deals`, { headers: auth, data: { name: `SYNTHETIC preserved evidence deal ${width}`, city: 'Columbus', state: 'OH', property_type: 'multifamily', units: 24, asking_price: 1500000 } });
        expect(dealResponse.status()).toBe(201);
        const originalDeal = await dealResponse.json();
        const legacy = await page.request.post(`${apiURL}/v1/buy-box`, { headers: auth, data: { asset_type: 'multifamily', locations: 'Columbus OH', min_price: 100000, max_price: 2000000, min_irr: .12 } });
        expect(legacy.status()).toBe(201);
        const originalLegacy = await (await page.request.get(`${apiURL}/v1/buy-box`, { headers: auth })).json();
        const address = `Synthetic Evidence Zero ${width}`;
        const content = `address,city,state,county,unit_count,owner_of_record,source_name,source_reference,checked_date\r\n${address},Columbus,OH,Franklin,0,,Synthetic baseline document,Synthetic recorded document 1,2026-12-25\r\n`;
        await page.goto('/property-intake');
        const input = page.getByLabel('Property CSV', { exact: true });
        await expect(input).toBeEnabled();
        await input.setInputFiles({ name: 'synthetic-evidence.csv', mimeType: 'text/csv', buffer: Buffer.from(content) });
        const previewEvent = page.waitForResponse(r => r.url().endsWith('/property-intake/preview') && r.request().method() === 'POST');
        await page.getByRole('button', { name: 'Preview CSV', exact: true }).click();
        expect((await previewEvent).status()).toBe(200);
        const importEvent = page.waitForResponse(r => r.url().endsWith('/property-intake/commit') && r.request().method() === 'POST');
        await page.getByRole('button', { name: 'Import 1 new properties', exact: true }).click();
        expect((await importEvent).status()).toBe(200);
        const properties = (await (await page.request.get(`${apiURL}/v1/property-intake`, { headers: auth })).json()).items;
        expect(properties).toHaveLength(1);
        const property = properties[0];
        expect((await page.request.put(`${apiURL}/v1/property-buy-box`, { headers: auth, data: { name: 'Synthetic zero criteria', state: 'OH', min_units: 0, max_units: 0, expected_version: 0 } })).status()).toBe(200);
        const originalFit = await (await page.request.get(`${apiURL}/v1/property-buy-box/properties`, { headers: auth })).json();
        await page.getByRole('region', { name: 'Saved research properties', exact: true }).getByRole('link', { name: 'View evidence', exact: true }).click();
        await expect(page).toHaveURL(new RegExp(`/property-evidence/${property.id}$`));
        await expect(page.getByRole('heading', { name: 'Property evidence', exact: true })).toBeVisible();
        const facts = page.getByRole('region', { name: 'Property facts', exact: true });
        const units = facts.getByRole('article', { name: 'Unit count', exact: true });
        await expect(units.getByText('Recorded value: 0', { exact: true })).toBeVisible();
        await expect(facts.getByRole('article', { name: 'Owner of record', exact: true }).getByText('Missing fact', { exact: true })).toBeVisible();
        await expect(page.getByRole('region', { name: 'Unconnected research areas', exact: true }).getByText('Not connected · Unknown', { exact: true })).toHaveCount(2);
        await expect(page.getByRole('region', { name: 'Recorded buy-box fit', exact: true })).toContainText('Fits stated criteria');
        const initial = await (await page.request.get(`${apiURL}/v1/property-evidence/${property.id}`, { headers: auth })).json();
        const form = page.getByRole('region', { name: 'Add manual evidence', exact: true });
        await form.getByRole('combobox', { name: 'Fact', exact: true }).selectOption('unit_count');
        await form.getByLabel('Recorded value', { exact: true }).fill('30');
        await form.getByLabel('Source name', { exact: true }).fill('Synthetic competing document');
        await form.getByLabel('Source reference', { exact: true }).fill('Synthetic recorded document 2');
        await form.getByLabel('Date checked', { exact: true }).fill('2026-12-25');
        await form.getByLabel('Fact as-of date', { exact: true }).fill('2026-01-01');
        await form.getByRole('combobox', { name: 'Property match', exact: true }).selectOption('analyst_asserted');
        const claimEvent = page.waitForResponse(r => r.url().endsWith(`/property-evidence/${property.id}/claims`) && r.request().method() === 'POST');
        await form.getByRole('button', { name: 'Record evidence claim', exact: true }).click();
        const claimResponse = await claimEvent;
        expect(claimResponse.status()).toBe(201);
        const claim = (await claimResponse.json()).claim;
        await expect(units.getByText('Conflicting recorded values', { exact: true })).toBeVisible();
        await expect(units.getByText('Recorded value: 0', { exact: true })).toBeVisible();
        await expect(units.getByText('Recorded value: 30', { exact: true })).toBeVisible();
        const history = page.getByRole('region', { name: 'Evidence sources and history', exact: true });
        const retained = history.getByRole('article', { name: `Evidence ${claim.id}`, exact: true });
        await expect(retained.getByText('Reference: Synthetic recorded document 2', { exact: true })).toBeVisible();
        await expect(retained.getByText('Checked: 2026-12-25 · Fact as of: 2026-01-01', { exact: true })).toBeVisible();
        expect((await page.request.get(`${apiURL}/v1/property-evidence/${property.id}/export?expected_fingerprint=${initial.snapshot_fingerprint}`, { headers: auth })).status()).toBe(409);
        await retained.getByLabel(`Withdrawal reason for ${claim.id}`, { exact: true }).fill('Synthetic property match disproved');
        const withdrawalEvent = page.waitForResponse(r => r.url().endsWith(`/claims/${claim.id}/withdraw`));
        await retained.getByRole('button', { name: `Withdraw evidence ${claim.id}`, exact: true }).click();
        expect((await withdrawalEvent).status()).toBe(200);
        await expect(retained.getByText('Withdrawal reason: Synthetic property match disproved', { exact: true })).toBeVisible();
        await expect(retained.getByText('Original value and sources remain in history.', { exact: true })).toBeVisible();
        await expect(units.getByText('Conflicting recorded values', { exact: true })).toHaveCount(0);
        await page.reload();
        await expect(history.getByText('Withdrawal reason: Synthetic property match disproved', { exact: true })).toBeVisible();
        const current = await (await page.request.get(`${apiURL}/v1/property-evidence/${property.id}`, { headers: auth })).json();
        const exportEvent = page.waitForEvent('download');
        await page.getByRole('button', { name: 'Export evidence JSON', exact: true }).click();
        const snapshot = await downloadedJSON(await exportEvent);
        expect(snapshot).toEqual(current);
        expect(snapshot.snapshot_fingerprint).not.toBe(initial.snapshot_fingerprint);
        expect(snapshot.claims.find((c: { id: string }) => c.id === claim.id).withdrawal_reason).toBe('Synthetic property match disproved');
        // A second editor changes the snapshot after it was rendered. Export must
        // refuse the stale binding and preserve the analyst's unsaved draft.
        await form.getByLabel('Recorded value', { exact: true }).fill('31');
        const otherClaim = await page.request.post(`${apiURL}/v1/property-evidence/${property.id}/claims`, { headers: auth, data: { fact_key: 'owner_of_record', value: 'Synthetic asserted owner', source_reference: 'Synthetic external edit' } });
        expect(otherClaim.status()).toBe(201);
        const staleExportEvent = page.waitForResponse(r => r.url().includes(`/property-evidence/${property.id}/export?`));
        await page.getByRole('button', { name: 'Export evidence JSON', exact: true }).click();
        expect((await staleExportEvent).status()).toBe(409);
        await expect(page.getByRole('alert')).toContainText('Evidence changed before export');
        await expect(form.getByLabel('Recorded value', { exact: true })).toHaveValue('31');
        await page.getByRole('button', { name: 'Refresh evidence', exact: true }).click();
        await expect(facts.getByRole('article', { name: 'Owner of record', exact: true }).getByText('Recorded value: Synthetic asserted owner', { exact: true })).toBeVisible();
        await expect(form.getByLabel('Recorded value', { exact: true })).toHaveValue('31');
        const outsiderResponse = await outsiderContext.request.post(`${apiURL}/v1/auth/register`, { data: { email: uniqueEmail(), password: PASSWORD, full_name: 'Synthetic outsider' } });
        expect(outsiderResponse.status()).toBe(201);
        const outsider = await outsiderResponse.json();
        expect((await outsiderContext.request.get(`${apiURL}/v1/property-evidence/${property.id}`, { headers: { Authorization: `Bearer ${outsider.access_token}` } })).status()).toBe(404);
        const viewerEmail = uniqueEmail();
        const viewerResponse = await viewerContext.request.post(`${apiURL}/v1/auth/register`, { data: { email: viewerEmail, password: PASSWORD, full_name: 'Synthetic viewer' } });
        expect(viewerResponse.status()).toBe(201);
        const viewer = await viewerResponse.json();
        expect((await page.request.post(`${apiURL}/v1/organizations/${owner.organization_id}/members`, { headers: auth, data: { email: viewerEmail, role: 'viewer' } })).status()).toBe(201);
        const switched = await viewerContext.request.post(`${apiURL}/v1/auth/switch-org`, { headers: { Authorization: `Bearer ${viewer.access_token}` }, data: { organization_id: owner.organization_id } });
        expect(switched.status()).toBe(200);
        const sharedViewer = await switched.json();
        expect((await viewerContext.request.post(`${apiURL}/v1/property-evidence/${property.id}/claims`, { headers: { Authorization: `Bearer ${sharedViewer.access_token}` }, data: { fact_key: 'unit_count', value: 99 } })).status()).toBe(403);
        expect((await (await page.request.get(`${apiURL}/v1/property-intake`, { headers: auth })).json()).items).toEqual(properties);
        expect(await (await page.request.get(`${apiURL}/v1/property-buy-box/properties`, { headers: auth })).json()).toEqual(originalFit);
        expect(await (await page.request.get(`${apiURL}/v1/deals/${originalDeal.id}`, { headers: auth })).json()).toEqual(originalDeal);
        expect(await (await page.request.get(`${apiURL}/v1/buy-box`, { headers: auth })).json()).toEqual(originalLegacy);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
        await page.screenshot({ path: test.info().outputPath(`property-evidence-${width}.png`), fullPage: true });
      } finally {
        await Promise.all([outsiderContext.close(), viewerContext.close()]);
      }
    });
  });
}
