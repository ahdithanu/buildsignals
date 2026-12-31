import { test, expect, type APIRequestContext } from '@playwright/test';
import { PASSWORD, uniqueEmail } from './helpers';

test.skip(process.env.RUN_GUIDED_LAYOUT_E2E !== '1', 'Guided responsive layout requires its explicit local acceptance flag');
const apiPort = process.env.E2E_API_PORT || '8000';
const webPort = process.env.E2E_WEB_PORT || '8080';
const webURL = `http://localhost:${webPort}`;

function denyExternalApiRequests(context: APIRequestContext, allowed: Set<string>) {
  for (const method of ['fetch', 'get', 'post', 'put', 'patch', 'delete', 'head'] as const) {
    const original = context[method].bind(context) as (...args: unknown[]) => Promise<unknown>;
    Object.defineProperty(context, method, { configurable: true, value: (target: string | { url(): string }, ...args: unknown[]) => {
      const url = typeof target === 'string' ? target : target.url();
      if (!allowed.has(new URL(url).origin)) return Promise.reject(new Error('External API request refused before forwarding'));
      return original(target, ...args);
    } });
  }
}

for (const width of [320, 1024]) {
  test.describe(`Guided layout ${width}px`, () => {
    test.use({ viewport: { width, height: 900 } });
    test('keeps onboarding and the two destinations usable without horizontal scrolling', async ({ page, request }) => {
      test.setTimeout(30_000);
      const allowed = new Set([`http://localhost:${apiPort}`, webURL, `http://127.0.0.1:${apiPort}`, `http://127.0.0.1:${webPort}`]);
      denyExternalApiRequests(page.context().request, allowed);
      denyExternalApiRequests(request, allowed);
      await expect(request.get('https://example.invalid/guided-layout-deny-control')).rejects.toThrow('refused before forwarding');
      await page.context().routeWebSocket('**/*', socket => allowed.has(new URL(socket.url().replace(/^ws/, 'http')).origin) ? socket.connectToServer() : socket.close({ code: 1008, reason: 'External WebSocket refused' }));
      await page.context().route('**/*', route => allowed.has(new URL(route.request().url()).origin) ? route.continue() : route.abort('blockedbyclient'));
      const errors: string[] = [];
      page.on('pageerror', error => errors.push(error.message));
      await page.goto('/register');
      await page.locator('#fullName').fill('SYNTHETIC responsive pilot reviewer');
      await page.locator('#email').fill(uniqueEmail());
      await page.locator('#password').fill(PASSWORD);
      await page.locator('#orgName').fill(`SYNTHETIC layout ${width}`);
      const registration = page.waitForResponse(response => response.url().endsWith('/auth/register') && response.request().method() === 'POST');
      await page.getByRole('button', { name: 'Create account', exact: true }).click();
      expect((await registration).status()).toBe(201);
      await expect(page).toHaveURL(webURL + '/');
      await expect(page.getByRole('heading', { name: 'Set up your workspace', exact: true })).toBeVisible();
      const progress = page.getByRole('navigation', { name: 'Onboarding progress', exact: true });
      await expect(progress.getByRole('button', { name: 'Step 2: Set buying criteria', exact: true })).toHaveAttribute('aria-current', 'step');
      await progress.getByRole('button', { name: 'Step 1: Create workspace', exact: true }).focus();
      await page.keyboard.press('Enter');
      await expect(page.getByRole('heading', { name: 'Create workspace', exact: true })).toBeFocused();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      await page.screenshot({ path: test.info().outputPath(`guided-setup-${width}.png`), fullPage: true });
      const navigation = page.getByRole('navigation', { name: width < 768 ? 'Mobile navigation' : 'Primary navigation', exact: true });
      await expect(navigation).toBeVisible();
      await expect(navigation.getByRole('link')).toHaveCount(2);
      await expect(navigation.getByRole('link', { name: 'Review Properties', exact: true })).toBeVisible();
      await navigation.getByRole('link', { name: 'Saved Shortlist', exact: true }).click();
      await expect(page.getByRole('heading', { name: 'Saved shortlist', exact: true })).toBeVisible();
      await expect(page.getByRole('heading', { name: 'No saved properties on this page', exact: true })).toBeVisible();
      await expect(page.getByRole('combobox', { name: 'Review status filter', exact: true })).toHaveValue('saved');
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      await page.screenshot({ path: test.info().outputPath(`guided-shortlist-${width}.png`), fullPage: true });
      expect(errors).toEqual([]);
    });
  });
}
