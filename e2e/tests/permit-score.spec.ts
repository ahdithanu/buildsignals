import { expect, test } from '@playwright/test';

test.skip(process.env.RUN_PERMIT_ACTIVITY_MAP_E2E !== '1', 'Requires opt-in disposable filing fixtures');

const apiOrigin = `http://localhost:${process.env.E2E_API_PORT || 8000}`;
const webOrigin = `http://localhost:${process.env.E2E_WEB_PORT || 8080}`;
const origins = new Set([apiOrigin, webOrigin]);

for (const viewport of [{ width: 1440, height: 1000 }, { width: 390, height: 844 }]) {
  test(`actual stored filing scores, filters and copy at ${viewport.width}px`, async ({ page, context }, info) => {
    test.setTimeout(120_000);
    const errors: string[] = [], writes: string[] = [], unexpected: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    await context.route('**/*', route => {
      const request = route.request(), url = new URL(request.url());
      if (['http:', 'https:'].includes(url.protocol) && !origins.has(url.origin)) {
        if (!['fonts.googleapis.com', 'va.vercel-scripts.com'].includes(url.hostname)) unexpected.push(url.hostname);
        return route.abort();
      }
      if (url.pathname.startsWith('/v1/') && !['GET', 'HEAD', 'OPTIONS'].includes(request.method())
          && !['/v1/auth/login', '/v1/auth/refresh'].includes(url.pathname)) writes.push(url.pathname);
      return route.continue();
    });
    await page.routeWebSocket('**/*', socket => {
      if (new URL(socket.url()).origin === webOrigin.replace('http:', 'ws:')) socket.connectToServer();
      else { unexpected.push('external-websocket'); socket.close(); }
    });
    await context.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: webOrigin });
    await page.setViewportSize(viewport);
    await page.goto('/login');
    await page.locator('#email').fill('synthetic-permit-map@example.com');
    await page.locator('#password').fill('E2ePermitMapOnly42!');
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await expect(page).toHaveURL(`${webOrigin}/`);
    const response = page.waitForResponse(r => new URL(r.url()).pathname === '/v1/permit-activity-scores');
    await page.goto('/signals');
    const report = await response;
    expect(report.status()).toBe(200);
    expect(report.headers()['cache-control']).toBe('no-store');
    const data = await report.json();
    expect(data.model_version).toBe('permit-recency-v1');
    expect(data.items).toHaveLength(4);
    expect(data.items.reduce((total: number, row: { total: number }) => total + row.total, 0)).toBe(350);
    expect(data.items.every((row: { score: number; dated: number; recent: number }) =>
      row.dated > 0 && row.score === Math.round(1000 * row.recent / row.dated) / 10)).toBe(true);
    const panel = page.getByRole('region', { name: 'Permit activity', exact: true });
    const jurisdictions = panel.getByRole('list', { name: 'Measured jurisdictions' });
    await expect(jurisdictions.getByRole('listitem')).toHaveCount(4);
    await expect(panel.getByText(/Not investment quality/)).toBeVisible();
    const state = panel.getByRole('combobox', { name: 'State', exact: true });
    await state.selectOption('OH');
    await expect(jurisdictions.getByRole('listitem')).toHaveCount(1);
    await expect(jurisdictions).toContainText('37 total'); // Includes all unmapped Ohio filings.
    const copy = panel.getByRole('button', { name: /Copy permit recency summary/ });
    await copy.focus();
    await expect(copy).toBeFocused();
    await page.keyboard.press('Enter');
    await expect(panel.getByRole('status')).toHaveText('Summary copied.');
    const copied = await page.evaluate(() => navigator.clipboard.readText());
    expect(copied).toContain('37 total');
    expect(copied).toContain('query time, not publisher freshness');
    expect(copied).toContain('Not investment quality');
    expect(copied).toContain('not a complete city inventory');
    expect(copied).not.toMatch(/https?:|source_id|raw_record|synthetic-permit-activity-/);
    await state.selectOption('FL');
    await expect(jurisdictions).toContainText('121 total');
    await expect(panel.getByText('Summary copied.')).toHaveCount(0);
    await state.selectOption('');
    await expect(jurisdictions.getByRole('listitem')).toHaveCount(4);
    await page.reload();
    await expect(jurisdictions.getByRole('listitem')).toHaveCount(4);
    // Real retry, with only this deliberately injected availability failure.
    await page.route('**/v1/permit-activity-scores?**', async route => {
      await route.fulfill({ status: 503, contentType: 'application/json', body: '{"detail":"Unavailable"}' });
    }, { times: 1 });
    await panel.getByRole('button', { name: 'Refresh permit activity scores' }).click();
    await expect(panel.getByRole('alert')).toContainText('could not be loaded');
    await expect(jurisdictions).toHaveCount(0);
    await panel.getByRole('button', { name: 'Retry permit activity scores' }).click();
    await expect(jurisdictions.getByRole('listitem')).toHaveCount(4);
    const dimensions = await panel.evaluate(element => ({
      width: innerWidth, document: document.documentElement.scrollWidth,
      panel: element.clientWidth, scroll: element.scrollWidth,
      buttons: [...element.querySelectorAll('button')].map(button => {
        const box = button.getBoundingClientRect();
        return { width: box.width, height: box.height, left: box.left, right: box.right };
      }),
    }));
    expect(dimensions.document).toBeLessThanOrEqual(dimensions.width);
    expect(dimensions.scroll).toBeLessThanOrEqual(dimensions.panel);
    for (const button of dimensions.buttons) {
      expect(button.width).toBeGreaterThanOrEqual(36);
      expect(button.height).toBeGreaterThanOrEqual(36);
      expect(button.left).toBeGreaterThanOrEqual(0);
      expect(button.right).toBeLessThanOrEqual(dimensions.width);
    }
    await page.evaluate(() => scrollTo(0, 0));
    await page.screenshot({ path: info.outputPath(`permit-score-viewport-${viewport.width}.png`) });
    await page.screenshot({ path: info.outputPath(`permit-score-full-${viewport.width}.png`), fullPage: true });
    await panel.screenshot({ path: info.outputPath(`permit-scores-${viewport.width}.png`) });
    expect(errors).toEqual([]);
    expect(writes).toEqual([]);
    expect(unexpected).toEqual([]);
  });
}
