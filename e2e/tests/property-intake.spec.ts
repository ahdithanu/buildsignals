import { test, expect, type Page, type Download } from '@playwright/test';
import { registerAndLogin, uniqueEmail, PASSWORD } from './helpers';

const apiURL = `http://localhost:${process.env.E2E_API_PORT || 8000}`;
const headers = ['address', 'city', 'state', 'zip_code', 'county', 'parcel_id', 'unit_count', 'owner_of_record', 'source_name', 'source_record_id', 'source_reference', 'checked_date'];
const csv = (rows: Record<string, string>[]) => '\ufeff' + [headers, ...rows.map(row => headers.map(key => row[key] ?? ''))]
  .map(row => row.map(value => '"' + value.replaceAll('"', '""') + '"').join(',')).join('\r\n') + '\r\n';
const row = (address: string, overrides: Record<string, string> = {}) => ({ address, city: 'Columbus', state: 'OH', zip_code: '43215', county: 'Franklin', parcel_id: '', unit_count: '24', owner_of_record: 'Synthetic Owner LLC', source_name: 'Customer research', source_record_id: address, source_reference: 'Synthetic customer document, page 2', checked_date: '2026-12-25', ...overrides });

async function readDownload(download: Download) {
  const stream = await download.createReadStream();
  if (!stream) throw new Error('Expected a downloaded CSV stream');
  const chunks: Buffer[] = [];
  for await (const chunk of stream) chunks.push(Buffer.from(chunk));
  return Buffer.concat(chunks).toString('utf8');
}

async function uploadPreview(page: Page, content: string) {
  // setInputFiles can bypass disabled controls; wait for the real user path.
  await expect(page.getByLabel('Property CSV', { exact: true })).toBeEnabled();
  await page.getByLabel('Property CSV', { exact: true }).setInputFiles({ name: 'synthetic-properties.csv', mimeType: 'text/csv', buffer: Buffer.from(content) });
  const response = page.waitForResponse(res => res.url().endsWith('/property-intake/preview') && res.request().method() === 'POST');
  await page.getByRole('button', { name: 'Preview CSV', exact: true }).click();
  const actual = await response;
  expect(actual.status()).toBe(200);
  return actual.json();
}

async function commitOne(page: Page) {
  const response = page.waitForResponse(res => res.url().endsWith('/property-intake/commit') && res.request().method() === 'POST');
  await page.getByRole('button', { name: 'Import 1 new properties', exact: true }).click();
  const actual = await response;
  expect(actual.status()).toBe(200);
  expect((await actual.json()).imported).toBe(1);
  await expect(page.getByRole('status').filter({ hasText: 'Imported 1 new properties.' })).toBeVisible();
}

for (const width of [1440, 390]) {
  test.describe(`CSV property intake ${width}px`, () => {
    test.use({ viewport: { width, height: 900 } });
    test('preview errors, import only new rows, preserve sources and underwriting, and reject foreign writes', async ({ page, browser }) => {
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
        const registration = page.waitForResponse(res => res.url().endsWith('/auth/register') && res.request().method() === 'POST');
        await registerAndLogin(page, uniqueEmail());
        const owner = await (await registration).json();
        const auth = { Authorization: `Bearer ${owner.access_token}` };
        const savedResponse = await page.request.post(`${apiURL}/v1/deals`, { headers: auth, data: { name: `SYNTHETIC existing underwriting ${width}`, city: 'Columbus', state: 'OH', property_type: 'multifamily', units: 24 } });
        expect(savedResponse.status()).toBe(201);
        const savedDeal = await savedResponse.json();
        const beforeDeals = await (await page.request.get(`${apiURL}/v1/deals`, { headers: auth })).json();
        await page.goto('/inbox');
        await page.getByRole('button', { name: 'Import CSV', exact: true }).click();
        await expect(page).toHaveURL(/\/property-intake$/);
        await expect(page.getByRole('heading', { name: 'Property intake', exact: true })).toBeVisible();
        const templateEvent = page.waitForEvent('download');
        await page.getByRole('button', { name: 'Download CSV template', exact: true }).click();
        const template = await readDownload(await templateEvent);
        expect(template).toContain('address,city,state');
        const first = row(`10 Synthetic Pilot Street ${width}`);
        const firstCSV = csv([first]);
        const firstPreview = await uploadPreview(page, firstCSV);
        expect(firstPreview.summary).toEqual({ new: 1, duplicate: 0, conflict: 0, invalid: 0 });
        expect((await (await page.request.get(`${apiURL}/v1/property-intake`, { headers: auth })).json()).items).toEqual([]);
        await commitOne(page);
        const second = row(`20 Synthetic Pilot Street ${width}`);
        const mixedCSV = csv([second, second, row(`30 Synthetic Pilot Street ${width}`, { unit_count: 'twenty' }), { ...first, owner_of_record: 'Conflicting asserted owner' }]);
        const preview = await uploadPreview(page, mixedCSV);
        expect(preview.summary).toEqual({ new: 1, duplicate: 1, conflict: 1, invalid: 1 });
        expect(preview.rows.map((item: { row_number: number }) => item.row_number)).toEqual([2, 3, 4, 5]);
        const previewRegion = page.getByRole('region', { name: 'CSV preview', exact: true });
        await expect(previewRegion.getByText('Row 4', { exact: true })).toBeVisible();
        await expect(previewRegion.getByText('Invalid', { exact: true })).toBeVisible();
        await expect(previewRegion.getByText('Conflict', { exact: true })).toBeVisible();
        const invalid = preview.rows.find((item: { status: string }) => item.status === 'invalid');
        expect(invalid.messages.length).toBeGreaterThan(0);
        await expect(previewRegion.getByText(invalid.messages[0], { exact: false }).first()).toBeVisible();
        expect((await (await page.request.get(`${apiURL}/v1/property-intake`, { headers: auth })).json()).items).toHaveLength(1);
        await commitOne(page);
        await page.reload();
        const saved = page.getByRole('region', { name: 'Saved research properties', exact: true });
        await expect(saved.getByText(first.address, { exact: true })).toBeVisible();
        await expect(saved.getByText(second.address, { exact: true })).toBeVisible();
        await expect(saved.getByText('Synthetic customer document, page 2', { exact: false })).toHaveCount(2);
        const exportEvent = page.waitForEvent('download');
        await page.getByRole('button', { name: 'Export properties CSV', exact: true }).click();
        const exported = await readDownload(await exportEvent);
        expect(exported).toContain(first.address);
        expect(exported).toContain(second.address);
        expect(exported).toContain('Synthetic customer document, page 2');
        expect(exported).toContain('2026-12-25');
        const repeated = await uploadPreview(page, mixedCSV);
        expect(repeated.summary).toEqual({ new: 0, duplicate: 2, conflict: 1, invalid: 1 });
        const repeatedCommit = await page.request.post(`${apiURL}/v1/property-intake/commit`, { headers: auth, multipart: { file: { name: 'synthetic.csv', mimeType: 'text/csv', buffer: Buffer.from(mixedCSV) }, preview_fingerprint: repeated.preview_fingerprint } });
        expect(repeatedCommit.status()).toBe(200);
        expect((await repeatedCommit.json()).imported).toBe(0);
        expect((await (await page.request.get(`${apiURL}/v1/property-intake`, { headers: auth })).json()).items).toHaveLength(2);
        const afterDeals = await (await page.request.get(`${apiURL}/v1/deals`, { headers: auth })).json();
        expect(afterDeals).toEqual(beforeDeals);
        const afterDeal = await (await page.request.get(`${apiURL}/v1/deals/${savedDeal.id}`, { headers: auth })).json();
        expect(afterDeal.assumptions).toEqual(savedDeal.assumptions);
        expect(afterDeal.outputs).toEqual(savedDeal.outputs);
        const outsiderResponse = await outsiderContext.request.post(`${apiURL}/v1/auth/register`, { data: { email: uniqueEmail(), password: PASSWORD, full_name: 'Synthetic outsider' } });
        expect(outsiderResponse.status()).toBe(201);
        const outsider = await outsiderResponse.json();
        const foreignAuth = { Authorization: `Bearer ${outsider.access_token}` };
        expect((await (await outsiderContext.request.get(`${apiURL}/v1/property-intake`, { headers: foreignAuth })).json()).items).toEqual([]);
        expect((await outsiderContext.request.post(`${apiURL}/v1/property-intake/commit`, { headers: foreignAuth, multipart: { file: { name: 'synthetic.csv', mimeType: 'text/csv', buffer: Buffer.from(mixedCSV) }, preview_fingerprint: repeated.preview_fingerprint } })).status()).toBe(409);
        const viewerEmail = uniqueEmail();
        const viewerResponse = await viewerContext.request.post(`${apiURL}/v1/auth/register`, { data: { email: viewerEmail, password: PASSWORD, full_name: 'Synthetic viewer' } });
        expect(viewerResponse.status()).toBe(201);
        const viewer = await viewerResponse.json();
        expect((await page.request.post(`${apiURL}/v1/organizations/${owner.organization_id}/members`, { headers: auth, data: { email: viewerEmail, role: 'viewer' } })).status()).toBe(201);
        const switched = await viewerContext.request.post(`${apiURL}/v1/auth/switch-org`, { headers: { Authorization: `Bearer ${viewer.access_token}` }, data: { organization_id: owner.organization_id } });
        expect(switched.status()).toBe(200);
        const viewerToken = await switched.json();
        expect((await viewerContext.request.post(`${apiURL}/v1/property-intake/commit`, { headers: { Authorization: `Bearer ${viewerToken.access_token}` }, multipart: { file: { name: 'synthetic.csv', mimeType: 'text/csv', buffer: Buffer.from(mixedCSV) }, preview_fingerprint: repeated.preview_fingerprint } })).status()).toBe(403);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
        await page.screenshot({ path: test.info().outputPath(`property-intake-${width}.png`), fullPage: true });
      } finally {
        await Promise.all([outsiderContext.close(), viewerContext.close()]);
      }
    });
  });
}
