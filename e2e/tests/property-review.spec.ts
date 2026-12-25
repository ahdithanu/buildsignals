import { test, expect } from '@playwright/test';
import { registerAndLogin, uniqueEmail, PASSWORD } from './helpers';

const apiURL = `http://localhost:${process.env.E2E_API_PORT || 8000}`;
for (const width of [1440, 390]) {
  test.describe(`Property review queue ${width}px`, () => {
    test.use({ viewport: { width, height: 900 } });
    test('saves, dismisses and follows up without changing facts or underwriting', async ({ page, browser }) => {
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
        const dealResponse = await page.request.post(`${apiURL}/v1/deals`, { headers: auth, data: { name: `SYNTHETIC preserved review deal ${width}`, city: 'Columbus', state: 'OH', property_type: 'multifamily', units: 24, asking_price: 1500000 } });
        expect(dealResponse.status()).toBe(201);
        const originalDeal = await dealResponse.json();
        const legacy = await page.request.post(`${apiURL}/v1/buy-box`, { headers: auth, data: { asset_type: 'multifamily', locations: 'Columbus OH', min_price: 100000, max_price: 2000000, min_irr: .12 } });
        expect(legacy.status()).toBe(201);
        const originalLegacy = await (await page.request.get(`${apiURL}/v1/buy-box`, { headers: auth })).json();
        const address = `Synthetic Review Zero ${width}`;
        const content = `address,city,state,county,unit_count,owner_of_record,source_name,source_reference,checked_date\r\n${address},Columbus,OH,Franklin,0,,Synthetic baseline document,Synthetic recorded document 1,2026-12-25\r\nSynthetic Review Other ${width},Columbus,OH,Franklin,24,Synthetic Owner LLC,Synthetic second document,Synthetic recorded document 2,2026-12-25\r\n`;
        await page.goto('/property-intake');
        const input = page.getByLabel('Property CSV', { exact: true });
        await expect(input).toBeEnabled();
        await input.setInputFiles({ name: 'synthetic-review.csv', mimeType: 'text/csv', buffer: Buffer.from(content) });
        const previewEvent = page.waitForResponse(r => r.url().endsWith('/property-intake/preview') && r.request().method() === 'POST');
        await page.getByRole('button', { name: 'Preview CSV', exact: true }).click();
        expect((await previewEvent).status()).toBe(200);
        const importEvent = page.waitForResponse(r => r.url().endsWith('/property-intake/commit') && r.request().method() === 'POST');
        await page.getByRole('button', { name: 'Import 2 new properties', exact: true }).click();
        expect((await importEvent).status()).toBe(200);
        const properties = (await (await page.request.get(`${apiURL}/v1/property-intake`, { headers: auth })).json()).items;
        expect(properties).toHaveLength(2);
        const property = properties.find((p: { address: string }) => p.address === address);
        expect((await page.request.put(`${apiURL}/v1/property-buy-box`, { headers: auth, data: { name: 'Synthetic review criteria', state: 'OH', min_units: 0, max_units: 300, expected_version: 0 } })).status()).toBe(200);
        const originalFit = await (await page.request.get(`${apiURL}/v1/property-buy-box/properties`, { headers: auth })).json();
        const originalEvidence = await (await page.request.get(`${apiURL}/v1/property-evidence/${property.id}`, { headers: auth })).json();
        await page.getByRole('link', { name: 'View review queue', exact: true }).click();
        await expect(page).toHaveURL(/\/property-review$/);
        await expect(page.getByRole('heading', { name: 'Property review queue', exact: true })).toBeVisible();
        const card = page.getByRole('article', { name: address, exact: true });
        await expect(card).toBeVisible();
        await expect(card).toContainText('Review status: Unreviewed');
        await card.getByRole('textbox', { name: 'Review note', exact: true }).fill('Synthetic shortlist reason');
        const writeEvent = page.waitForResponse(r => r.url().endsWith(`/property-review/${property.id}`) && r.request().method() === 'PUT');
        await card.getByRole('button', { name: 'Save property', exact: true }).click();
        expect((await writeEvent).status()).toBe(200);
        await expect(card).toContainText('Review status: Saved');
        await page.reload();
        await expect(card.getByRole('textbox', { name: 'Review note', exact: true })).toHaveValue('Synthetic shortlist reason');
        await card.getByRole('button', { name: 'Dismiss property', exact: true }).click();
        await expect(card).toContainText('Review status: Dismissed');
        await card.getByLabel('Follow-up date (optional)', { exact: true }).fill('2027-01-31');
        await card.getByRole('textbox', { name: 'Review note', exact: true }).fill('Synthetic follow-up source recheck');
        await card.getByRole('button', { name: 'Follow up', exact: true }).click();
        await expect(card).toContainText('Review status: Follow-up');
        await page.getByRole('combobox', { name: 'Review status filter', exact: true }).selectOption('follow_up');
        await expect(page.getByRole('article')).toHaveCount(1);
        await expect(card.getByLabel('Follow-up date (optional)', { exact: true })).toHaveValue('2027-01-31');
        await page.reload();
        await expect(card.getByRole('textbox', { name: 'Review note', exact: true })).toHaveValue('Synthetic follow-up source recheck');
        // Another editor wins; current draft must survive the rejected CAS write.
        const queue = await (await page.request.get(`${apiURL}/v1/property-review`, { headers: auth })).json();
        const version = queue.items.find((x: { property: { id: string } }) => x.property.id === property.id).review.version;
        expect((await page.request.put(`${apiURL}/v1/property-review/${property.id}`, { headers: auth, data: { status: 'saved', expected_version: version, note: 'Synthetic concurrent editor', follow_up_date: null } })).status()).toBe(200);
        await card.getByRole('textbox', { name: 'Review note', exact: true }).fill('Synthetic unsaved draft');
        const stale = page.waitForResponse(r => r.url().endsWith(`/property-review/${property.id}`) && r.request().method() === 'PUT');
        await card.getByRole('button', { name: 'Dismiss property', exact: true }).click();
        expect((await stale).status()).toBe(409);
        await expect(card.getByRole('alert')).toContainText('changed');
        await expect(card.getByRole('textbox', { name: 'Review note', exact: true })).toHaveValue('Synthetic unsaved draft');
        await page.getByRole('combobox', { name: 'Review status filter', exact: true }).selectOption('all');
        await page.getByRole('button', { name: 'Refresh queue (discard drafts)', exact: true }).click();
        await expect(card).toContainText('Review status: Saved');
        await card.getByRole('button', { name: 'Reset to unreviewed', exact: true }).click();
        await expect(card).toContainText('Review status: Unreviewed');
        await card.getByRole('link', { name: 'View evidence', exact: true }).click();
        await expect(page).toHaveURL(new RegExp(`/property-evidence/${property.id}$`));
        await expect(page.getByRole('heading', { name: 'Property evidence', exact: true })).toBeVisible();
        const outsiderResponse = await outsiderContext.request.post(`${apiURL}/v1/auth/register`, { data: { email: uniqueEmail(), password: PASSWORD, full_name: 'Synthetic outsider' } });
        expect(outsiderResponse.status()).toBe(201);
        const outsider = await outsiderResponse.json();
        const outsiderAuth = { Authorization: `Bearer ${outsider.access_token}` };
        expect((await outsiderContext.request.get(`${apiURL}/v1/property-review`, { headers: outsiderAuth })).status()).toBe(200);
        expect((await (await outsiderContext.request.get(`${apiURL}/v1/property-review`, { headers: outsiderAuth })).json()).items).toEqual([]);
        expect((await outsiderContext.request.put(`${apiURL}/v1/property-review/${property.id}`, { headers: outsiderAuth, data: { status: 'saved', expected_version: 0, note: null, follow_up_date: null } })).status()).toBe(404);
        const viewerEmail = uniqueEmail();
        const viewerResponse = await viewerContext.request.post(`${apiURL}/v1/auth/register`, { data: { email: viewerEmail, password: PASSWORD, full_name: 'Synthetic viewer' } });
        expect(viewerResponse.status()).toBe(201);
        const viewer = await viewerResponse.json();
        expect((await page.request.post(`${apiURL}/v1/organizations/${owner.organization_id}/members`, { headers: auth, data: { email: viewerEmail, role: 'viewer' } })).status()).toBe(201);
        const switched = await viewerContext.request.post(`${apiURL}/v1/auth/switch-org`, { headers: { Authorization: `Bearer ${viewer.access_token}` }, data: { organization_id: owner.organization_id } });
        expect(switched.status()).toBe(200);
        const sharedViewer = await switched.json();
        expect((await viewerContext.request.put(`${apiURL}/v1/property-review/${property.id}`, { headers: { Authorization: `Bearer ${sharedViewer.access_token}` }, data: { status: 'saved', expected_version: 0, note: null, follow_up_date: null } })).status()).toBe(403);
        expect((await (await page.request.get(`${apiURL}/v1/property-intake`, { headers: auth })).json()).items).toEqual(properties);
        expect(await (await page.request.get(`${apiURL}/v1/property-buy-box/properties`, { headers: auth })).json()).toEqual(originalFit);
        expect(await (await page.request.get(`${apiURL}/v1/property-evidence/${property.id}`, { headers: auth })).json()).toEqual(originalEvidence);
        expect(await (await page.request.get(`${apiURL}/v1/deals/${originalDeal.id}`, { headers: auth })).json()).toEqual(originalDeal);
        expect(await (await page.request.get(`${apiURL}/v1/buy-box`, { headers: auth })).json()).toEqual(originalLegacy);
        await page.goto('/property-review');
        await expect(card).toBeVisible();
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
        await page.screenshot({ path: test.info().outputPath(`property-review-${width}.png`), fullPage: true });
      } finally {
        await Promise.all([outsiderContext.close(), viewerContext.close()]);
      }
    });
  });
}
