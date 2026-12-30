import { test, expect, type Page } from '@playwright/test';
import { registerAndLogin, signOut, uniqueEmail, PASSWORD } from './helpers';

const apiURL = `http://localhost:${process.env.E2E_API_PORT || 8000}`;

async function registerWorkspace(page: Page, email: string) {
  const response = page.waitForResponse(res => res.url().endsWith('/auth/register') && res.request().method() === 'POST');
  await registerAndLogin(page, email);
  return (await response).json();
}

async function addDeal(page: Page, name: string) {
  await page.goto('/inbox');
  await page.getByRole('button', { name: /^Add Deal$/i }).first().click();
  await page.locator('#deal-name').fill(name);
  await page.locator('#deal-address').fill('100 Synthetic Pilot Street');
  await page.locator('#deal-source').fill('SYNTHETIC local acceptance only');
  await page.getByLabel('Asset Type', { exact: true }).click();
  await page.getByRole('option', { name: 'Multifamily', exact: true }).click();
  await page.getByLabel('Market', { exact: true }).click();
  await page.getByRole('option', { name: 'Columbus, OH', exact: true }).click();
  const response = page.waitForResponse(res => res.url().endsWith('/deals') && res.request().method() === 'POST');
  await page.getByRole('dialog').getByRole('button', { name: 'Add Deal', exact: true }).click();
  const created = await response;
  expect(created.status()).toBe(201);
  const deal = await created.json();
  await expect(page.getByRole('cell', { name, exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('cell', { name, exact: true })).toBeVisible();
  return deal;
}

for (const width of [1440, 390]) {
  test.describe(`private pilot workspace ${width}px`, () => {
    test.use({ viewport: { width, height: 900 } });
    test('registered teammate joins, switches, saves and exports without crossing tenant boundaries', async ({ page, browser }) => {
      test.setTimeout(120_000);
      const contexts = await Promise.all([browser.newContext({ viewport: { width, height: 900 } }), browser.newContext()]);
      try {
        for (const context of [page.context(), ...contexts]) {
          await context.route('**/*', route => {
            const url = new URL(route.request().url());
            return ['localhost', '127.0.0.1'].includes(url.hostname) ? route.continue() : route.abort();
          });
        }
        const editorPage = await contexts[0].newPage();
        const outsiderPage = await contexts[1].newPage();
        const editorEmail = uniqueEmail();
        const admin = await registerWorkspace(page, uniqueEmail());
        const editor = await registerWorkspace(editorPage, editorEmail);
        const outsider = await registerWorkspace(outsiderPage, uniqueEmail());
        expect(new Set([admin.organization_id, editor.organization_id, outsider.organization_id]).size).toBe(3);
        const populated = await addDeal(page, `SYNTHETIC shared property ${width}`);

        await page.goto('/team');
        await page.locator('#invite_email').fill(editorEmail);
        const membershipResponse = page.waitForResponse(res => res.url().endsWith(`/organizations/${admin.organization_id}/members`) && res.request().method() === 'POST');
        await page.getByRole('button', { name: 'Add member', exact: true }).click();
        expect((await membershipResponse).status()).toBe(201);
        await expect(page.getByText(editorEmail, { exact: true })).toBeVisible();

        await signOut(editorPage);
        await editorPage.locator('#email').fill(editorEmail);
        await editorPage.locator('#password').fill(PASSWORD);
        await editorPage.getByRole('button', { name: /^Sign in$/i }).click();
        await expect(editorPage).toHaveURL(/\/$/);
        const organizationsResponse = editorPage.waitForResponse(res => res.url().endsWith('/organizations/me'));
        await editorPage.goto('/settings');
        const organizations = await (await organizationsResponse).json();
        expect(organizations.map((item: { organization: { id: string } }) => item.organization.id).sort()).toEqual([admin.organization_id, editor.organization_id].sort());
        const workspaceSelect = editorPage.getByRole('combobox', { name: 'Workspace', exact: true });
        await expect(workspaceSelect.locator(`option[value="${admin.organization_id}"]`)).toBeAttached({ timeout: 5000 });
        await workspaceSelect.selectOption(admin.organization_id);
        const switchResponse = editorPage.waitForResponse(res => res.url().endsWith('/auth/switch-org') && res.request().method() === 'POST');
        await editorPage.getByRole('button', { name: 'Switch workspace', exact: true }).click();
        const shared = await (await switchResponse).json();
        expect(shared.organization_id).toBe(admin.organization_id);
        expect(shared.role).toBe('editor');
        await editorPage.goto('/inbox');
        await expect(editorPage.getByRole('cell', { name: populated.name, exact: true })).toBeVisible();
        const saved = await addDeal(editorPage, `SYNTHETIC editor property ${width}`);

        await editorPage.goto(`/deal/${saved.id}`);
        const screen = editorPage.getByRole('region', { name: 'Acquisition buy-box screen' });
        const downloadEvent = editorPage.waitForEvent('download');
        await screen.getByRole('button', { name: 'Download acquisition screen', exact: true }).click();
        const download = await downloadEvent;
        const stream = await download.createReadStream();
        if (!stream) throw new Error('Missing acquisition export stream');
        const chunks: Buffer[] = [];
        for await (const chunk of stream) chunks.push(Buffer.from(chunk));
        const exported = JSON.parse(Buffer.concat(chunks).toString('utf8'));
        expect(exported.screen.deal_id).toBe(saved.id);
        expect(exported.screen.evidence_verified).toBe(false);
        await editorPage.reload();
        await screen.getByText('Screening history', { exact: true }).click();
        await expect(screen.getByRole('button', { name: /^Download saved screen/ })).toHaveCount(1);

        const foreignHeaders = { Authorization: `Bearer ${outsider.access_token}` };
        expect((await outsiderPage.request.get(`${apiURL}/v1/deals/${saved.id}`, { headers: foreignHeaders })).status()).toBe(404);
        expect((await outsiderPage.request.patch(`${apiURL}/v1/deals/${saved.id}`, { headers: foreignHeaders, data: { name: 'Unauthorized overwrite' } })).status()).toBe(404);
        expect((await outsiderPage.request.post(`${apiURL}/v1/auth/switch-org`, { headers: foreignHeaders, data: { organization_id: admin.organization_id } })).status()).toBe(403);
        const ownList = await (await outsiderPage.request.get(`${apiURL}/v1/deals`, { headers: foreignHeaders })).json();
        expect(ownList).toEqual([]);

        // Downgrade the same member and issue a fresh role-bearing session.
        const adminHeaders = { Authorization: `Bearer ${admin.access_token}` };
        expect((await page.request.patch(`${apiURL}/v1/organizations/${admin.organization_id}/members/${editor.user_id}`, { headers: adminHeaders, data: { role: 'viewer' } })).status()).toBe(200);
        const viewerResponse = await editorPage.request.post(`${apiURL}/v1/auth/switch-org`, { headers: { Authorization: `Bearer ${shared.access_token}` }, data: { organization_id: admin.organization_id } });
        expect(viewerResponse.status()).toBe(200);
        const viewer = await viewerResponse.json();
        expect(viewer.role).toBe('viewer');
        const viewerHeaders = { Authorization: `Bearer ${viewer.access_token}` };
        expect((await editorPage.request.get(`${apiURL}/v1/deals/${saved.id}`, { headers: viewerHeaders })).status()).toBe(200);
        expect((await editorPage.request.post(`${apiURL}/v1/deals`, { headers: viewerHeaders, data: { name: 'Forbidden viewer write' } })).status()).toBe(403);
        expect((await editorPage.request.patch(`${apiURL}/v1/deals/${saved.id}`, { headers: viewerHeaders, data: { name: 'Forbidden viewer edit' } })).status()).toBe(403);
        await page.goto('/inbox');
        await expect(page.getByRole('cell', { name: saved.name, exact: true })).toBeVisible();
        await page.screenshot({ path: test.info().outputPath(`pilot-workspace-${width}.png`), fullPage: true });
      } finally {
        await Promise.allSettled(contexts.map(context => context.close()));
      }
    });
  });
}
