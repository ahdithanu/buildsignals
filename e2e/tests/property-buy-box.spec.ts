import { test, expect, type Download } from '@playwright/test';
import { registerAndLogin, uniqueEmail, PASSWORD } from './helpers';

const apiURL = `http://localhost:${process.env.E2E_API_PORT || 8000}`;
const headers = ['address', 'city', 'state', 'zip_code', 'county', 'parcel_id', 'unit_count', 'owner_of_record', 'source_name', 'source_record_id', 'source_reference', 'checked_date'];
function csv(rows: Record<string, string>[]) {
  return '\ufeff' + [headers, ...rows.map(row => headers.map(key => row[key] ?? ''))]
    .map(row => row.map(value => '"' + value.replaceAll('"', '""') + '"').join(',')).join('\r\n') + '\r\n';
}
function row(address: string, unit_count: string, changes: Record<string, string> = {}) {
  return { address, city: 'Columbus', state: 'OH', county: 'Franklin', unit_count,
    source_name: 'Synthetic customer research', source_record_id: address,
    source_reference: 'Synthetic source document, page 2', checked_date: '2026-01-01', ...changes };
}
async function downloadText(download: Download) {
  const stream = await download.createReadStream();
  if (!stream) throw new Error('Expected source-bearing fit CSV download');
  const chunks: Buffer[] = [];
  for await (const chunk of stream) chunks.push(Buffer.from(chunk));
  return Buffer.concat(chunks).toString('utf8');
}

for (const width of [1440, 390]) {
  test.describe(`Saved property buy box ${width}px`, () => {
    test.use({ viewport: { width, height: 900 } });
    test('saves criteria, explains fit and unknowns for imported properties, and preserves underwriting', async ({ page, browser }) => {
      test.setTimeout(90_000);
      const outsiderContext = await browser.newContext();
      const viewerContext = await browser.newContext();
      try {
        for (const context of [page.context(), outsiderContext, viewerContext]) {
          await context.route('**/*', route => {
            const hostname = new URL(route.request().url()).hostname;
            return ['localhost', '127.0.0.1'].includes(hostname) ? route.continue() : route.abort();
          });
        }
        const registration = page.waitForResponse(response => response.url().endsWith('/auth/register') && response.request().method() === 'POST');
        await registerAndLogin(page, uniqueEmail());
        const owner = await (await registration).json();
        const auth = { Authorization: `Bearer ${owner.access_token}` };
        const dealResponse = await page.request.post(`${apiURL}/v1/deals`, { headers: auth, data: {
          name: `SYNTHETIC unchanged saved deal ${width}`, city: 'Columbus', state: 'OH', units: 24, property_type: 'multifamily', asking_price: 1500000,
        } });
        expect(dealResponse.status()).toBe(201);
        const originalDeal = await dealResponse.json();
        const legacyResponse = await page.request.post(`${apiURL}/v1/buy-box`, { headers: auth, data: {
          asset_type: 'multifamily', locations: 'Columbus OH', min_price: 100000, max_price: 2000000, min_irr: 0.12,
        } });
        expect(legacyResponse.status()).toBe(201);
        const originalLegacy = await (await page.request.get(`${apiURL}/v1/buy-box`, { headers: auth })).json();
        const addresses = {
          min: `20 Synthetic Units ${width}`, max: `100 Synthetic Units ${width}`,
          below: `19 Synthetic Units ${width}`, above: `101 Synthetic Units ${width}`,
          unknownUnits: `Missing Units ${width}`, unknownCounty: `Missing County ${width}`,
          otherState: `Tennessee Synthetic ${width}`, zero: `Zero Units ${width}`,
        };
        const content = csv([
          row(addresses.min, '20'), row(addresses.max, '100'), row(addresses.below, '19'), row(addresses.above, '101'),
          row(addresses.unknownUnits, ''), row(addresses.unknownCounty, '24', { county: '' }),
          row(addresses.otherState, '', { state: 'TN', city: 'Nashville' }), row(addresses.zero, '0'),
        ]);
        const file = { name: 'synthetic-fit-properties.csv', mimeType: 'text/csv', buffer: Buffer.from(content) };
        const previewResponse = await page.request.post(`${apiURL}/v1/property-intake/preview`, { headers: auth, multipart: { file } });
        expect(previewResponse.status()).toBe(200);
        const preview = await previewResponse.json();
        expect(preview.summary.new).toBe(8);
        const commit = await page.request.post(`${apiURL}/v1/property-intake/commit`, { headers: auth, multipart: { file, preview_fingerprint: preview.preview_fingerprint } });
        expect(commit.status()).toBe(200);
        expect((await commit.json()).imported).toBe(8);
        await page.goto('/property-intake');
        await page.getByRole('link', { name: 'Set property buy box', exact: true }).click();
        await expect(page).toHaveURL(/\/property-buy-box$/);
        await expect(page.getByRole('heading', { name: 'Property buy box', exact: true })).toBeVisible();
        const results = page.getByRole('region', { name: 'Property fit results', exact: true });
        const applied = page.getByRole('region', { name: 'Applied saved buy box', exact: true });
        const card = (address: string) => results.getByRole('article', { name: address, exact: true });
        await expect(card(addresses.min).getByText('No buy box saved', { exact: true })).toBeVisible();
        await page.getByRole('button', { name: 'Use Ohio pilot preset', exact: true }).click();
        await page.getByLabel('Buy box name', { exact: true }).fill('Synthetic Ohio multifamily');
        await expect(page.getByLabel('Minimum units', { exact: true })).toHaveValue('20');
        await expect(page.getByLabel('Maximum units', { exact: true })).toHaveValue('100');
        await expect(card(addresses.min).getByText('No buy box saved', { exact: true })).toBeVisible();
        let savedEvent = page.waitForResponse(response => response.url().endsWith('/property-buy-box') && response.request().method() === 'PUT');
        await page.getByRole('button', { name: 'Save buy box', exact: true }).click();
        const firstResponse = await savedEvent;
        expect(firstResponse.status()).toBe(200);
        const first = (await firstResponse.json()).buy_box;
        expect(first.version).toBe(1);
        await expect(applied.getByText('Synthetic Ohio multifamily · version 1', { exact: true })).toBeVisible();
        for (const address of [addresses.min, addresses.max]) await expect(card(address).getByText('Fits stated criteria', { exact: true })).toBeVisible();
        for (const address of [addresses.below, addresses.above, addresses.otherState, addresses.zero]) await expect(card(address).getByText('Excluded', { exact: true })).toBeVisible();
        for (const address of [addresses.unknownUnits, addresses.unknownCounty]) await expect(card(address).getByText('Unknown', { exact: true })).toBeVisible();
        await expect(card(addresses.min).getByText('Synthetic source document, page 2', { exact: false })).toBeVisible();
        await page.getByLabel('Minimum units', { exact: true }).fill('21');
        await expect(page.getByText('Unsaved draft. Results use the saved criteria below.', { exact: true })).toBeVisible();
        await expect(card(addresses.min).getByText('Fits stated criteria', { exact: true })).toBeVisible();
        await expect(applied.getByText('Synthetic Ohio multifamily · version 1', { exact: true })).toBeVisible();
        savedEvent = page.waitForResponse(response => response.url().endsWith('/property-buy-box') && response.request().method() === 'PUT');
        await page.getByRole('button', { name: 'Save buy box', exact: true }).click();
        const secondResponse = await savedEvent;
        expect(secondResponse.status()).toBe(200);
        expect((await secondResponse.json()).buy_box.version).toBe(2);
        await expect(card(addresses.min).getByText('Excluded', { exact: true })).toBeVisible();
        await page.reload();
        await expect(applied.getByText('Synthetic Ohio multifamily · version 2', { exact: true })).toBeVisible();
        await expect(page.getByLabel('Minimum units', { exact: true })).toHaveValue('21');
        await expect(card(addresses.min).getByText('Excluded', { exact: true })).toBeVisible();
        const exportEvent = page.waitForEvent('download');
        await page.getByRole('button', { name: 'Export fit results CSV', exact: true }).click();
        const exported = await downloadText(await exportEvent);
        expect(exported).toContain('buy_box_version');
        expect(exported).toContain('checked_date,evidence_status,independently_verified,buy_box_id');
        expect(exported).toContain(`,unreviewed,false,${first.id},Synthetic Ohio multifamily,2,`);
        expect(exported).toContain(`${first.id},Synthetic Ohio multifamily,2,`);
        expect(exported).toContain('property-buy-box-v1');
        expect(exported).toContain('Synthetic source document, page 2');
        const stale = await page.request.put(`${apiURL}/v1/property-buy-box`, { headers: auth, data: {
          name: 'Stale overwrite', state: 'OH', county: 'Franklin', min_units: 20, max_units: 100, expected_version: 1,
        } });
        expect(stale.status()).toBe(409);
        const external = await page.request.put(`${apiURL}/v1/property-buy-box`, { headers: auth, data: {
          name: 'Synthetic external edit', state: 'OH', county: 'Franklin', min_units: 22, max_units: 100, expected_version: 2,
        } });
        expect(external.status()).toBe(200);
        expect((await external.json()).buy_box.version).toBe(3);
        await page.getByLabel('Minimum units', { exact: true }).fill('23');
        const conflictEvent = page.waitForResponse(response => response.url().endsWith('/property-buy-box') && response.request().method() === 'PUT');
        await page.getByRole('button', { name: 'Save buy box', exact: true }).click();
        expect((await conflictEvent).status()).toBe(409);
        await expect(page.getByRole('alert')).toContainText('Your draft is preserved');
        await expect(page.getByLabel('Minimum units', { exact: true })).toHaveValue('23');
        await page.getByRole('button', { name: 'Reload saved buy box', exact: true }).click();
        await expect(applied.getByText('Synthetic external edit · version 3', { exact: true })).toBeVisible();
        await expect(page.getByLabel('Minimum units', { exact: true })).toHaveValue('22');
        const outsiderResponse = await outsiderContext.request.post(`${apiURL}/v1/auth/register`, { data: { email: uniqueEmail(), password: PASSWORD, full_name: 'Synthetic outsider' } });
        expect(outsiderResponse.status()).toBe(201);
        const outsider = await outsiderResponse.json();
        const foreignAuth = { Authorization: `Bearer ${outsider.access_token}` };
        expect(await (await outsiderContext.request.get(`${apiURL}/v1/property-buy-box`, { headers: foreignAuth })).json()).toEqual({ buy_box: null });
        expect((await (await outsiderContext.request.get(`${apiURL}/v1/property-buy-box/properties`, { headers: foreignAuth })).json()).items).toEqual([]);
        const viewerEmail = uniqueEmail();
        const viewerResponse = await viewerContext.request.post(`${apiURL}/v1/auth/register`, { data: { email: viewerEmail, password: PASSWORD, full_name: 'Synthetic viewer' } });
        expect(viewerResponse.status()).toBe(201);
        const viewer = await viewerResponse.json();
        expect((await page.request.post(`${apiURL}/v1/organizations/${owner.organization_id}/members`, { headers: auth, data: { email: viewerEmail, role: 'viewer' } })).status()).toBe(201);
        const switched = await viewerContext.request.post(`${apiURL}/v1/auth/switch-org`, { headers: { Authorization: `Bearer ${viewer.access_token}` }, data: { organization_id: owner.organization_id } });
        expect(switched.status()).toBe(200);
        const sharedViewer = await switched.json();
        expect((await viewerContext.request.put(`${apiURL}/v1/property-buy-box`, { headers: { Authorization: `Bearer ${sharedViewer.access_token}` }, data: { name: 'Forbidden viewer change', state: 'OH', county: null, min_units: null, max_units: null, expected_version: 3 } })).status()).toBe(403);
        expect(await (await page.request.get(`${apiURL}/v1/deals/${originalDeal.id}`, { headers: auth })).json()).toEqual(originalDeal);
        expect(await (await page.request.get(`${apiURL}/v1/buy-box`, { headers: auth })).json()).toEqual(originalLegacy);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
        await page.screenshot({ path: test.info().outputPath(`property-buy-box-${width}.png`), fullPage: true });
      } finally {
        await Promise.all([outsiderContext.close(), viewerContext.close()]);
      }
    });
  });
}
