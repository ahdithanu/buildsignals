import { test, expect, type APIResponse, type BrowserContext, type Download, type Page } from '@playwright/test';
import { PASSWORD, uniqueEmail } from './helpers';

// Generated research fixtures only. API writes below set up a separate financial
// baseline and tenant permissions; the primary pilot journey uses the UI.
test.skip(process.env.RUN_GUIDED_PILOT_E2E !== '1', 'Guided pilot journey requires its explicit local acceptance flag');
test.use({ actionTimeout: 15_000, navigationTimeout: 30_000 });
const apiPort = process.env.E2E_API_PORT || '8000';
const webPort = process.env.E2E_WEB_PORT || '8080';
const apiURL = `http://localhost:${apiPort}`;
const webURL = `http://localhost:${webPort}`;

async function result(response: APIResponse, status = 200) {
  expect(response.status()).toBe(status);
  return response.json();
}
async function signup(page: Page, email: string, workspace: string) {
  await page.goto('/register');
  await page.locator('#fullName').fill('SYNTHETIC guided pilot user');
  await page.locator('#email').fill(email);
  await page.locator('#password').fill(PASSWORD);
  await page.locator('#orgName').fill(workspace);
  const response = page.waitForResponse(r => r.url().endsWith('/auth/register') && r.request().method() === 'POST');
  await page.getByRole('button', { name: 'Create account', exact: true }).click();
  const registered = await result(await response, 201);
  await expect(page).toHaveURL(webURL + '/');
  return registered;
}
async function ownedNetwork(context: BrowserContext) {
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    return url.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(url.hostname)
      && [apiPort, webPort].includes(url.port) ? route.continue() : route.abort();
  });
}
async function downloadText(download: Download) {
  const stream = await download.createReadStream();
  if (!stream) throw new Error('Expected a downloaded source-bound brief');
  const chunks: Buffer[] = [];
  for await (const chunk of stream) chunks.push(Buffer.from(chunk));
  return Buffer.concat(chunks).toString('utf8');
}
async function switchWorkspace(page: Page, organizationId: string) {
  await page.goto('/settings');
  const selector = page.getByRole('combobox', { name: 'Workspace', exact: true });
  await expect(selector.locator(`option[value="${organizationId}"]`)).toBeAttached();
  await selector.selectOption(organizationId);
  const response = page.waitForResponse(r => r.url().endsWith('/auth/switch-org') && r.request().method() === 'POST');
  await page.getByRole('button', { name: 'Switch workspace', exact: true }).click();
  const switched = await result(await response);
  expect(switched.organization_id).toBe(organizationId);
  return switched;
}
const fields = ['address', 'city', 'state', 'county', 'unit_count', 'owner_of_record', 'source_name', 'source_record_id', 'source_reference', 'checked_date'];
function csv(rows: Record<string, string>[]) {
  return '\ufeff' + [fields, ...rows.map(row => fields.map(key => row[key] ?? ''))]
    .map(row => row.map(value => '"' + value.replaceAll('"', '""') + '"').join(',')).join('\r\n') + '\r\n';
}
function property(address: string, unit_count: string) {
  return { address, unit_count, city: 'Columbus', state: 'OH', county: 'Franklin', owner_of_record: 'SYNTHETIC owner LLC',
    source_name: 'SYNTHETIC customer document', source_record_id: address, source_reference: 'SYNTHETIC property list page 1', checked_date: '2026-12-25' };
}

for (const width of [1440, 390]) {
  test.describe(`Guided pilot ${width}px`, () => {
    test.use({ viewport: { width, height: 900 } });
    test('guides a private workspace to a saved source-bound shortlist without changing underwriting', async ({ page, browser }) => {
      test.setTimeout(180_000);
      const viewerContext = await browser.newContext({ viewport: { width, height: 900 } });
      const otherContext = await browser.newContext({ viewport: { width, height: 900 } });
      const contexts = [viewerContext, otherContext];
      try {
        for (const context of [page.context(), ...contexts]) await ownedNetwork(context);
        const pageErrors: string[] = [];
        page.on('pageerror', error => pageErrors.push(error.message));
        const ownerEmail = uniqueEmail();
        const workspaceName = `SYNTHETIC guided buyer ${width}`;
        const owner = await signup(page, ownerEmail, workspaceName);
        let auth = { Authorization: `Bearer ${owner.access_token}` };
        const progress = page.getByRole('navigation', { name: 'Onboarding progress', exact: true });
        await expect(page.getByRole('heading', { name: 'Set up your workspace', exact: true })).toBeVisible();
        await expect(progress.getByRole('button', { name: 'Step 2: Set buying criteria', exact: true })).toHaveAttribute('aria-current', 'step');
        await page.reload();
        await expect(progress.getByRole('button', { name: 'Step 2: Set buying criteria', exact: true })).toHaveAttribute('aria-current', 'step');
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
        await page.screenshot({ path: test.info().outputPath(`guided-onboarding-${width}.png`), fullPage: true });

        const deal = await result(await page.request.post(`${apiURL}/v1/deals`, { headers: auth, data: {
          name: `SYNTHETIC preserved guided financial deal ${width}`, city: 'Columbus', state: 'OH', units: 24,
          property_type: 'multifamily', asking_price: 1500000,
        } }), 201);
        await result(await page.request.put(`${apiURL}/v1/deals/${deal.id}/assumptions`, { headers: auth, data: {
          purchase_price: 1500000, closing_costs_pct: .02, renovation_cost: 50000, loan_amount: 1000000,
          interest_rate: .06, loan_term_years: 30, gross_rental_income: 240000, vacancy_pct: .05,
          opex_pct: .35, cap_rate_market: .055, exit_cap_rate: .06, hold_period_years: 5, rent_growth_pct: .03,
        } }));
        const outputs = await result(await page.request.post(`${apiURL}/v1/deals/${deal.id}/recalculate`, { headers: auth }));
        expect(outputs.noi).toBeGreaterThan(0);
        expect(outputs.dscr).toBeGreaterThan(0);
        const dealBefore = await result(await page.request.get(`${apiURL}/v1/deals/${deal.id}`, { headers: auth }));
        await result(await page.request.post(`${apiURL}/v1/buy-box`, { headers: auth, data: {
          asset_type: 'multifamily', locations: 'Columbus OH', min_price: 100000, max_price: 2000000, min_irr: .12,
        } }), 201);
        const legacyBefore = await result(await page.request.get(`${apiURL}/v1/buy-box`, { headers: auth }));
        await page.reload();
        await expect(progress.getByRole('button', { name: 'Step 2: Set buying criteria', exact: true })).toHaveAttribute('aria-current', 'step');

        await page.getByRole('link', { name: 'Set buying criteria', exact: true }).click();
        await expect(page).toHaveURL(/\/property-buy-box$/);
        await page.getByRole('button', { name: 'Use Ohio pilot preset', exact: true }).click();
        await page.getByLabel('Buy box name', { exact: true }).fill('SYNTHETIC Ohio 20–100 units');
        const savedCriteria = page.waitForResponse(r => r.url().endsWith('/property-buy-box') && r.request().method() === 'PUT');
        await page.getByRole('button', { name: 'Save buy box', exact: true }).click();
        expect((await savedCriteria).status()).toBe(200);
        await page.getByRole('link', { name: 'Continue setup', exact: true }).click();
        await expect(progress.getByRole('button', { name: 'Step 3: Import properties', exact: true })).toHaveAttribute('aria-current', 'step');
        await page.getByRole('link', { name: 'Import property CSV', exact: true }).click();
        await expect(page).toHaveURL(/\/property-intake$/);
        const templateEvent = page.waitForEvent('download');
        await page.getByRole('button', { name: 'Download CSV template', exact: true }).click();
        expect(await downloadText(await templateEvent)).toContain('address,city,state');
        const fitAddress = `SYNTHETIC guided fit ${width}`;
        const unknownAddress = `SYNTHETIC guided unknown ${width}`;
        const excludedAddress = `SYNTHETIC guided excluded ${width}`;
        const content = csv([property(fitAddress, '24'), property(unknownAddress, ''), property(excludedAddress, '120'), property(`SYNTHETIC invalid ${width}`, 'twenty')]);
        await page.getByLabel('Property CSV', { exact: true }).setInputFiles({ name: 'synthetic-guided.csv', mimeType: 'text/csv', buffer: Buffer.from(content) });
        let previewEvent = page.waitForResponse(r => r.url().endsWith('/property-intake/preview') && r.request().method() === 'POST');
        await page.getByRole('button', { name: 'Preview CSV', exact: true }).click();
        const preview = await result(await previewEvent);
        expect(preview.summary).toEqual({ new: 3, duplicate: 0, conflict: 0, invalid: 1 });
        await expect(page.getByRole('region', { name: 'CSV preview', exact: true })).toContainText('Row 5');
        expect((await result(await page.request.get(`${apiURL}/v1/property-intake`, { headers: auth }))).items).toEqual([]);
        const importedEvent = page.waitForResponse(r => r.url().endsWith('/property-intake/commit') && r.request().method() === 'POST');
        await page.getByRole('button', { name: 'Import 3 new properties', exact: true }).click();
        expect((await result(await importedEvent)).imported).toBe(3);
        previewEvent = page.waitForResponse(r => r.url().endsWith('/property-intake/preview') && r.request().method() === 'POST');
        await page.getByRole('button', { name: 'Preview CSV', exact: true }).click();
        expect((await result(await previewEvent)).summary).toEqual({ new: 0, duplicate: 3, conflict: 0, invalid: 1 });
        await expect(page.getByRole('button', { name: 'Import 0 new properties', exact: true })).toBeDisabled();
        const properties = (await result(await page.request.get(`${apiURL}/v1/property-intake`, { headers: auth }))).items;
        expect(properties).toHaveLength(3);
        const selected = properties.find((p: { address: string }) => p.address === fitAddress);
        expect(selected).toBeTruthy();
        await page.getByRole('link', { name: 'Continue setup', exact: true }).click();
        await expect(progress.getByRole('button', { name: 'Step 4: Review your first property', exact: true })).toHaveAttribute('aria-current', 'step');
        await page.getByRole('link', { name: 'Review properties', exact: true }).first().click();
        await expect(page).toHaveURL(/\/review-properties$/);
        await expect(page.getByRole('heading', { name: 'Review properties', exact: true })).toBeVisible();
        const card = page.getByRole('article', { name: fitAddress, exact: true });
        await expect(card).toBeVisible();
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
        await page.screenshot({ path: test.info().outputPath(`guided-review-${width}.png`), fullPage: true });
        await card.locator('summary').filter({ hasText: 'Fit and missing facts' }).click();
        await expect(card).toContainText('Fits stated criteria');
        const unknownCard = page.getByRole('article', { name: unknownAddress, exact: true });
        await unknownCard.locator('summary').filter({ hasText: 'Fit and missing facts' }).click();
        await expect(unknownCard).toContainText('Fit unknown');
        await expect(unknownCard).toContainText('Unit count');
        const excludedCard = page.getByRole('article', { name: excludedAddress, exact: true });
        await excludedCard.locator('summary').filter({ hasText: 'Fit and missing facts' }).click();
        await expect(excludedCard).toContainText('Outside stated criteria');
        await card.locator('summary').filter({ hasText: 'Add a note or follow-up date' }).click();
        await card.getByLabel('Review note', { exact: true }).fill('SYNTHETIC check original owner document');
        const savedEvent = page.waitForResponse(r => r.url().endsWith(`/property-review/${selected.id}`) && r.request().method() === 'PUT');
        await card.getByRole('button', { name: 'Save property', exact: true }).click();
        const saved = await result(await savedEvent);
        expect(saved.review.status).toBe('saved');
        await unknownCard.locator('summary').filter({ hasText: 'Add a note or follow-up date' }).click();
        await unknownCard.getByLabel('Follow-up date (optional)', { exact: true }).fill('2027-02-01');
        const followUpEvent = page.waitForResponse(r => r.url().endsWith('/property-review/' + properties.find((p: { address: string }) => p.address === unknownAddress).id) && r.request().method() === 'PUT');
        await unknownCard.getByRole('button', { name: 'Follow up', exact: true }).click();
        expect((await result(await followUpEvent)).review).toMatchObject({ status: 'follow_up', follow_up_date: '2027-02-01' });
        const navigation = page.getByRole('navigation', { name: width < 768 ? 'Mobile navigation' : 'Primary navigation', exact: true });
        await expect(navigation.getByRole('link', { name: 'Review Properties', exact: true })).toBeVisible();
        const shortlistLink = navigation.getByRole('link', { name: 'Saved Shortlist', exact: true });
        await shortlistLink.focus();
        await expect(shortlistLink).toBeFocused();
        await shortlistLink.press('Enter');
        await expect(page).toHaveURL(/\/shortlist$/);
        await expect(page.getByRole('heading', { name: 'Saved shortlist', exact: true })).toBeVisible();
        await card.locator('summary').filter({ hasText: 'Add a note or follow-up date' }).click();
        const storedNote = card.getByRole('textbox', { name: 'Review note', exact: true });
        await expect(storedNote).toBeVisible();
        await expect(storedNote).toHaveValue('SYNTHETIC check original owner document');
        await expect(page.getByRole('article', { name: unknownAddress, exact: true })).toHaveCount(0);
        await page.getByRole('combobox', { name: 'Review status filter', exact: true }).selectOption('follow_up');
        await expect(page.getByRole('article', { name: unknownAddress, exact: true })).toContainText('2027-02-01');
        await expect(card).toHaveCount(0);
        await page.getByRole('combobox', { name: 'Review status filter', exact: true }).selectOption('saved');
        await page.reload();
        await expect(card).toBeVisible();
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
        await page.screenshot({ path: test.info().outputPath(`guided-shortlist-${width}.png`), fullPage: true });
        await card.getByRole('link', { name: 'View brief', exact: true }).click();
        await expect(page.getByRole('heading', { name: 'Property brief', exact: true })).toBeVisible();
        const brief = await result(await page.request.get(`${apiURL}/v1/property-brief/${selected.id}`, { headers: auth }));
        expect(brief.evidence.recorded_fit.status).toBe('fit');
        expect(brief.review.note).toBe('SYNTHETIC check original owner document');
        const exportedEvent = page.waitForEvent('download');
        await page.getByRole('button', { name: 'Export brief JSON', exact: true }).click();
        expect(JSON.parse(await downloadText(await exportedEvent))).toEqual(brief);

        const otherPage = await otherContext.newPage();
        otherPage.on('pageerror', error => pageErrors.push(error.message));
        const otherWorkspaceName = `SYNTHETIC other buyer ${width}`;
        const other = await signup(otherPage, uniqueEmail(), otherWorkspaceName);
        const otherAuth = { Authorization: `Bearer ${other.access_token}` };
        expect((await result(await otherPage.request.get(`${apiURL}/v1/property-intake`, { headers: otherAuth }))).items).toEqual([]);
        expect((await otherPage.request.get(`${apiURL}/v1/property-brief/${selected.id}`, { headers: otherAuth })).status()).toBe(404);
        await result(await otherPage.request.post(`${apiURL}/v1/organizations/${other.organization_id}/members`, { headers: otherAuth, data: { email: ownerEmail, role: 'editor' } }), 201);
        await switchWorkspace(page, other.organization_id);
        await page.goto('/');
        await expect(page.getByRole('heading', { name: 'Set up your workspace', exact: true })).toBeVisible();
        await expect(progress.getByRole('button', { name: 'Step 2: Set buying criteria', exact: true })).toHaveAttribute('aria-current', 'step');
        await progress.getByRole('button', { name: 'Step 1: Create workspace', exact: true }).click();
        await expect(page.getByText(otherWorkspaceName, { exact: true })).toBeVisible();
        await page.goto('/shortlist');
        await expect(page.getByRole('article', { name: fitAddress, exact: true })).toHaveCount(0);
        const restored = await switchWorkspace(page, owner.organization_id);
        auth = { Authorization: `Bearer ${restored.access_token}` };
        await page.goto('/shortlist');
        await expect(card).toBeVisible();

        const viewerPage = await viewerContext.newPage();
        viewerPage.on('pageerror', error => pageErrors.push(error.message));
        const viewerEmail = uniqueEmail();
        const viewer = await signup(viewerPage, viewerEmail, `SYNTHETIC viewer private ${width}`);
        await result(await page.request.post(`${apiURL}/v1/organizations/${owner.organization_id}/members`, { headers: auth, data: { email: viewerEmail, role: 'viewer' } }), 201);
        const sharedViewer = await switchWorkspace(viewerPage, owner.organization_id);
        expect(sharedViewer.role).toBe('viewer');
        await viewerPage.goto('/shortlist');
        await expect(viewerPage.getByRole('article', { name: fitAddress, exact: true })).toBeVisible();
        await expect(viewerPage.getByRole('button', { name: 'Save property', exact: true })).toHaveCount(0);
        await expect(viewerPage.getByText(/read-only access/i)).toBeVisible();
        expect((await viewerPage.request.put(`${apiURL}/v1/property-review/${selected.id}`, { headers: { Authorization: `Bearer ${sharedViewer.access_token}` }, data: { status: 'dismissed', expected_version: saved.review.version, note: null, follow_up_date: null } })).status()).toBe(403);
        expect(viewer.organization_id).not.toBe(owner.organization_id);

        const dismissedEvent = page.waitForResponse(r => r.url().endsWith(`/property-review/${selected.id}`) && r.request().method() === 'PUT');
        await card.getByRole('button', { name: 'Dismiss property', exact: true }).click();
        expect((await result(await dismissedEvent)).review.status).toBe('dismissed');
        await expect(card).toHaveCount(0);
        await page.reload();
        await expect(card).toHaveCount(0);
        expect(await result(await page.request.get(`${apiURL}/v1/deals/${deal.id}`, { headers: auth }))).toEqual(dealBefore);
        expect(await result(await page.request.get(`${apiURL}/v1/buy-box`, { headers: auth }))).toEqual(legacyBefore);
        expect(await result(await page.request.get(`${apiURL}/v1/property-intake`, { headers: auth }))).toMatchObject({ items: expect.arrayContaining(properties) });
        expect(pageErrors).toEqual([]);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
        await page.screenshot({ path: test.info().outputPath(`guided-pilot-${width}.png`), fullPage: true });
      } finally {
        await Promise.allSettled(contexts.map(context => context.close()));
      }
    });
  });
}
