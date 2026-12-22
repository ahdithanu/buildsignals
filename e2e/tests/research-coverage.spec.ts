import { expect, test, type Locator, type Page, type TestInfo } from '@playwright/test';
import { readFile } from 'node:fs/promises';
import { registerAndLogin, signOut, uniqueEmail } from './helpers';

test.skip(process.env.RUN_RESEARCH_COVERAGE_E2E !== '1', 'Requires owned SQLite CSV fixture and external socket guard');

const api = `http://localhost:${process.env.E2E_API_PORT || 8000}`;
const web = `http://localhost:${process.env.E2E_WEB_PORT || 8080}`;
const privateData = /https?:\/\/|fhfa\.gov|census\.gov|source_id|raw_record|sha256|synthetic-research-(?:ca|fl|tx|ny)-/i;
type Metro = { cbsa: string; name: string; score: number | null };
type Catalogue = { model_version: string; input_mode: string; year: number; captured_at: string; cohort_size: number; metros: Metro[] };
type Regions = { measured_at: string; total_records: number; total_jurisdictions: number;
  regions: { state: string; total: number; jurisdictions: number }[] };
type Scores = { offset: number; next_offset: number | null; items: {
  state: string; jurisdiction: string; total: number; undated: number; dated: number;
}[] };

function responseFor(page: Page, pathname: string, matches: (url: URL) => boolean = () => true) {
  return page.waitForResponse(response => {
    const url = new URL(response.url());
    return url.origin === api && url.pathname === `/v1/${pathname}`
      && response.request().method() === 'GET' && matches(url);
  });
}

async function screenshot(page: Page, panel: Locator, info: TestInfo, name: string) {
  await expect(panel).toBeVisible();
  const bounds = await panel.evaluate(element => ({
    viewport: innerWidth, document: document.documentElement.scrollWidth,
    panel: element.clientWidth, scroll: element.scrollWidth,
    controls: [...element.querySelectorAll('button,select,input')].filter(node => (node as HTMLElement).offsetParent)
      .map(node => { const box = node.getBoundingClientRect(); return { left: box.left, right: box.right, width: box.width }; }),
  }));
  expect(bounds.document, 'No document overflow').toBeLessThanOrEqual(bounds.viewport);
  expect(bounds.scroll, 'No panel overflow').toBeLessThanOrEqual(bounds.panel);
  for (const control of bounds.controls) {
    expect(control.left).toBeGreaterThanOrEqual(0);
    expect(control.right).toBeLessThanOrEqual(bounds.viewport);
    expect(control.width).toBeGreaterThan(0);
  }
  const image = await panel.screenshot({ path: info.outputPath(`${name}.png`), animations: 'disabled' });
  await panel.getByRole('heading', { level: 2 }).evaluate(heading => {
    window.scrollTo({ top: window.scrollY + heading.getBoundingClientRect().top - 72, behavior: 'instant' });
  });
  await page.screenshot({ path: info.outputPath(`${name}-viewport.png`), fullPage: false, animations: 'disabled' });
  const pixels = await page.evaluate(async dataURL => {
    const image = new Image();
    image.src = dataURL;
    await image.decode();
    const canvas = document.createElement('canvas');
    canvas.width = image.naturalWidth; canvas.height = image.naturalHeight;
    const context = canvas.getContext('2d')!;
    context.drawImage(image, 0, 0);
    const { data } = context.getImageData(0, 0, canvas.width, canvas.height);
    const colors = new Set<number>();
    let opaque = 0;
    for (let index = 0; index < data.length; index += 4) {
      if (data[index + 3]) opaque++;
      colors.add((data[index] << 16) | (data[index + 1] << 8) | data[index + 2]);
    }
    return { width: canvas.width, height: canvas.height, colors: colors.size, opaque };
  }, `data:image/png;base64,${image.toString('base64')}`);
  expect(pixels.width).toBeGreaterThan(200);
  expect(pixels.height).toBeGreaterThan(100);
  expect(pixels.colors, 'Actual panel pixels must not be blank').toBeGreaterThan(16);
  expect(pixels.opaque).toBeGreaterThan(pixels.width * pixels.height * .9);
  await info.attach(`${name}-pixels`, { body: JSON.stringify(pixels), contentType: 'application/json' });
}

for (const viewport of [{ width: 1440, height: 1000 }, { width: 390, height: 844 }]) {
  test(`packaged catalogue and independent multi-region CSV inventory at ${viewport.width}px`, async ({ page, context, request }, info) => {
    test.setTimeout(240_000);
    const errors: string[] = [], unexpected: string[] = [], optional: string[] = [], writes: string[] = [], details: string[] = [];
    const downloads: string[] = [];
    let readJourney = true;
    page.on('pageerror', error => errors.push(error.message));
    page.on('download', download => downloads.push(download.suggestedFilename()));
    page.on('request', request => {
      const url = new URL(request.url());
      if (url.pathname === '/v1/investment-areas') details.push(url.searchParams.get('cbsa') || '');
      if (readJourney && url.pathname.startsWith('/v1/') && !['GET', 'HEAD', 'OPTIONS'].includes(request.method())
          && !['/v1/auth/login', '/v1/auth/refresh'].includes(url.pathname)) writes.push(url.pathname);
    });
    await context.route('**/*', route => {
      const url = new URL(route.request().url());
      if (['http:', 'https:'].includes(url.protocol) && ![api, web].includes(url.origin)) {
        const allowedOptional = (url.origin === 'https://fonts.googleapis.com' && url.pathname === '/css2')
          || (url.origin === 'https://va.vercel-scripts.com' && url.pathname === '/v1/script.debug.js');
        (allowedOptional ? optional : unexpected).push(url.href);
        return route.abort('blockedbyclient');
      }
      return route.continue();
    });
    await page.routeWebSocket('**/*', socket => {
      if (new URL(socket.url()).origin === web.replace('http:', 'ws:')) socket.connectToServer();
      else { unexpected.push('external-websocket'); socket.close(); }
    });
    await page.setViewportSize(viewport);
    for (const endpoint of ['investment-areas/metros', 'permit-activity-regions', 'permit-activity-scores']) {
      expect((await request.get(`${api}/v1/${endpoint}`)).status(), `${endpoint} requires authentication`).toBe(401);
    }
    await page.goto('/login');
    await page.locator('#email').fill(`synthetic-research-${viewport.width}@example.com`);
    await page.locator('#password').fill('E2eResearchCoverage42!');
    const login = page.waitForResponse(response => new URL(response.url()).pathname === '/v1/auth/login');
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    const token = (await (await login).json()).access_token as string;
    expect(token).toBeTruthy();
    await expect(page).toHaveURL(`${web}/`);
    const headers = { Authorization: `Bearer ${token}` };
    const businessState = async () => {
      const response = await request.get(`${api}/v1/__e2e/research-coverage/business-state`, { headers });
      expect(response.status()).toBe(200);
      return response.json();
    };
    const before = await businessState();
    const catalogueResponse = responseFor(page, 'investment-areas/metros');
    const regionsResponse = responseFor(page, 'permit-activity-regions');
    const scoresResponse = responseFor(page, 'permit-activity-scores');
    await page.goto('/signals');
    const research = page.getByRole('region', { name: 'Investment areas', exact: true });
    const activity = page.getByRole('region', { name: 'Permit activity', exact: true });
    const metro = research.getByRole('combobox', { name: 'Metro', exact: true });
    const rows = activity.getByRole('list', { name: 'Measured jurisdictions' });
    const list = research.getByRole('list', { name: 'Research metros', exact: true });
    const search = research.getByRole('searchbox', { name: 'Search research metros' });
    const catalogueHTTP = await catalogueResponse, regionsHTTP = await regionsResponse, scoresHTTP = await scoresResponse;
    for (const response of [catalogueHTTP, regionsHTTP, scoresHTTP]) {
      expect(response.status()).toBe(200);
      expect(response.headers()['cache-control']).toBe('no-store');
    }
    const catalogue: Catalogue = await catalogueHTTP.json();
    const regions: Regions = await regionsHTTP.json();
    const scores: Scores = await scoresHTTP.json();
    expect(Object.keys(catalogue).sort()).toEqual(['captured_at', 'cohort_size', 'input_mode', 'metros', 'model_version', 'year']);
    expect(catalogue).toMatchObject({ year: 2025, input_mode: 'release_reference', model_version: 'metro-research-v0.3' });
    const packaged = JSON.parse(await readFile(new URL('../../app/data/investment-reference-2025.json', import.meta.url), 'utf8'));
    const expectedCodes = [...new Set<string>([...Object.keys(packaged.snapshot.context_metros),
      ...packaged.snapshot.metros.map((item: Metro) => item.cbsa)])].sort();
    expect(catalogue.metros.map(item => item.cbsa).sort()).toEqual(expectedCodes);
    expect(catalogue.cohort_size).toBe(packaged.snapshot.metros.length);
    expect(Date.parse(catalogue.captured_at)).toBe(Date.parse(packaged.snapshot.captured_at));
    for (const item of catalogue.metros) {
      expect(Object.keys(item).sort()).toEqual(['cbsa', 'name', 'score']);
      if (item.score !== null) { expect(item.score).toBeGreaterThanOrEqual(0); expect(item.score).toBeLessThanOrEqual(1); }
    }
    expect(JSON.stringify(catalogue)).not.toMatch(privateData);
    expect(regions).toMatchObject({ total_records: 60, total_jurisdictions: 30,
      regions: ['CA', 'FL', 'TX'].map(state => ({ state, total: 20, jurisdictions: 10 })) });
    expect(Number.isFinite(Date.parse(regions.measured_at))).toBe(true);
    expect(JSON.stringify(regions)).not.toMatch(privateData);
    expect(scores.items).toHaveLength(25);
    expect(scores.items.every(item => item.total === 2 && item.undated === 1 && item.dated === 1)).toBe(true);
    await expect(activity.getByRole('heading', { name: 'All regions: 60 records | 30 jurisdictions', exact: true })).toBeVisible();
    await expect(activity.getByText(/Includes unlocated and undated records/)).toBeVisible();
    await expect(rows.getByRole('listitem')).toHaveCount(25);
    await expect(metro).toHaveValue('');
    await expect(research.getByRole('meter')).toHaveCount(0);
    expect(details, 'No automatic Ocala or other metro detail request').toEqual([]);
    expect(await metro.locator('option').evaluateAll(options => options.map(option => (option as HTMLOptionElement).value)))
      .toEqual(['', ...catalogue.metros.map(item => item.cbsa)]);

    // Exhaust the actual bounded UI pages, rather than accepting the first 25.
    const exposed: string[] = [];
    for (let offset = 0; offset < catalogue.metros.length; offset += 25) {
      const expected = catalogue.metros.slice(offset, offset + 25);
      await expect(list.getByRole('listitem')).toHaveCount(expected.length);
      const names = await list.getByRole('button').allTextContents();
      expect(names).toEqual(expected.map(item => `${item.name} (${item.cbsa})`));
      exposed.push(...names);
      if (offset + 25 < catalogue.metros.length) await research.getByRole('button', { name: 'Next metros', exact: true }).click();
    }
    expect(new Set(exposed).size).toBe(catalogue.metros.length);
    await expect(research.getByRole('button', { name: 'Next metros', exact: true })).toBeDisabled();
    const scored = catalogue.metros.find(item => item.score !== null && !['36100', '45300'].includes(item.cbsa))!;
    expect(scored).toBeTruthy();
    await search.fill(scored.cbsa);
    await expect(list.getByRole('listitem')).toHaveCount(1);
    await expect(research.getByRole('button', { name: 'Previous metros', exact: true })).toBeDisabled();
    const detailResponse = responseFor(page, 'investment-areas', url => url.searchParams.get('cbsa') === scored.cbsa);
    await list.getByRole('button', { name: `${scored.name} (${scored.cbsa})`, exact: true }).click();
    const detailHTTP = await detailResponse;
    expect(detailHTTP.status()).toBe(200);
    const detail = await detailHTTP.json();
    expect(detail.market.score).toBe(scored.score);
    await expect(research.getByLabel('Research score', { exact: true })).toHaveAttribute('value', String(scored.score));
    await expect(rows.getByRole('listitem')).toHaveCount(25);
    await screenshot(page, research, info, `scored-metro-${viewport.width}`);
    const tampaResponse = responseFor(page, 'investment-areas', url => url.searchParams.get('cbsa') === '45300');
    await metro.selectOption('45300');
    const tampa = await (await tampaResponse).json();
    expect(tampa.market.score).toBeNull();
    expect(tampa.market.momentum_percentile).toBeNull();
    expect(tampa.market.supply_percentile).toBeNull();
    await expect(research.getByText('Research score Unavailable', { exact: true })).toBeVisible();
    await expect(research.getByLabel('Research score', { exact: true })).toHaveCount(0);
    await expect(research.getByText('Research score Unavailable / 1', { exact: true })).toHaveCount(0);
    await screenshot(page, research, info, `null-tampa-${viewport.width}`);
    await metro.selectOption('');
    await search.fill('No such SYNTHETIC research metro');
    await expect(research.getByText('No research metros match this search.', { exact: true })).toBeVisible();
    await search.fill('');
    await expect(list.getByRole('listitem')).toHaveCount(25);
    await expect(research.getByRole('button', { name: 'Previous metros', exact: true })).toBeDisabled();
    await page.reload();
    await expect(metro).toHaveValue('');
    await expect(search).toHaveValue('');
    await expect(list.getByRole('listitem')).toHaveCount(25);
    await screenshot(page, research, info, `catalogue-overview-${viewport.width}`);

    const nextPage = responseFor(page, 'permit-activity-scores', url => url.searchParams.get('offset') === '25');
    await activity.getByRole('button', { name: 'Next jurisdictions', exact: true }).click();
    const second: Scores = await (await nextPage).json();
    expect(second.items).toHaveLength(5);
    expect(second.offset).toBe(25);
    expect(second.next_offset).toBeNull();
    const all = [...scores.items, ...second.items];
    expect(new Set(all.map(item => `${item.state}/${item.jurisdiction}`)).size).toBe(30);
    expect(all.reduce((sum, item) => sum + item.total, 0)).toBe(regions.total_records);
    expect(all.reduce((sum, item) => sum + item.undated, 0)).toBe(30);
    await expect(rows.getByRole('listitem')).toHaveCount(5);
    await activity.getByRole('button', { name: 'California', exact: true }).click();
    const state = activity.getByRole('combobox', { name: 'State', exact: true });
    await expect(state).toHaveValue('CA');
    await expect(rows.getByRole('listitem')).toHaveCount(10);
    await expect(activity.getByRole('button', { name: 'Previous jurisdictions', exact: true })).toBeDisabled();
    for (const code of ['FL', 'TX']) {
      await state.selectOption(code);
      await expect(rows.getByRole('listitem')).toHaveCount(10);
      await expect(rows).toContainText(`Synthetic ${code} district`);
      await expect(rows).not.toContainText('Synthetic CA district');
    }
    await state.selectOption('');
    await expect(rows.getByRole('listitem')).toHaveCount(25);
    await screenshot(page, activity, info, `all-regions-${viewport.width}`);

    // Only negative responses are controlled; every recovered success is real.
    await page.route('**/v1/permit-activity-scores?**', route => route.fulfill({
      status: 503, contentType: 'application/json', body: '{"detail":"Transient fixture failure"}',
    }), { times: 1 });
    await activity.getByRole('button', { name: 'Refresh permit activity scores' }).click();
    await expect(activity.getByRole('alert')).toContainText('could not be loaded');
    await expect(rows).toHaveCount(0);
    await expect(list.getByRole('listitem')).toHaveCount(25);
    await metro.selectOption(scored.cbsa);
    await expect(research.getByLabel('Research score', { exact: true })).toHaveAttribute('value', String(scored.score));
    await activity.getByRole('button', { name: 'Retry permit activity scores' }).click();
    await expect(rows.getByRole('listitem')).toHaveCount(25);
    await page.route('**/v1/permit-activity-regions', route => route.fulfill({
      status: 503, contentType: 'application/json', body: '{"detail":"Transient fixture failure"}',
    }), { times: 1 });
    await activity.getByRole('button', { name: 'Refresh permit activity scores' }).click();
    await expect(activity.getByRole('alert')).toContainText('Permit region summary could not be loaded');
    await expect(activity.getByRole('heading', { name: /All regions:/ })).toHaveCount(0);
    await expect(research.getByLabel('Research score', { exact: true })).toHaveAttribute('value', String(scored.score));
    await activity.getByRole('button', { name: 'Retry permit regions', exact: true }).click();
    await expect(activity.getByRole('heading', { name: 'All regions: 60 records | 30 jurisdictions', exact: true })).toBeVisible();
    await page.route('**/v1/investment-areas/metros', route => route.fulfill({
      status: 503, contentType: 'application/json', body: '{"detail":"Transient fixture failure"}',
    }), { times: 1 });
    await research.getByRole('button', { name: 'Refresh investment areas' }).click();
    await expect(research.getByRole('alert')).toContainText('could not be loaded');
    await expect(research.getByLabel('Research score', { exact: true })).toHaveCount(0);
    await expect(list).toHaveCount(0);
    await expect(rows.getByRole('listitem')).toHaveCount(25);
    await expect(activity.getByRole('heading', { name: 'All regions: 60 records | 30 jurisdictions', exact: true })).toBeVisible();
    await research.getByRole('button', { name: 'Retry', exact: true }).click();
    await expect(metro).toHaveValue(scored.cbsa);
    await expect(research.getByLabel('Research score', { exact: true })).toHaveAttribute('value', String(scored.score));
    await metro.selectOption('');
    await expect(list.getByRole('listitem')).toHaveCount(25);
    expect(await businessState(), 'All feature reads, filters, retries and reloads leave business data unchanged').toEqual(before);

    const intake = await request.post(`${api}/v1/__e2e/research-coverage/intake`, { headers });
    expect(intake.status()).toBe(200);
    expect(await intake.json()).toEqual({ inserted: 2, state: 'NY', jurisdictions_added: 1 });
    const afterIntake = await businessState();
    expect(afterIntake).not.toEqual(before);
    const refreshedRegions = responseFor(page, 'permit-activity-regions');
    await activity.getByRole('button', { name: 'Refresh permit activity scores' }).click();
    const fresh: Regions = await (await refreshedRegions).json();
    expect(Date.parse(fresh.measured_at)).toBeGreaterThanOrEqual(Date.parse(regions.measured_at));
    expect(fresh.total_records).toBe(62);
    expect(fresh.total_jurisdictions).toBe(31);
    expect(fresh.regions).toEqual(['CA', 'FL', 'NY', 'TX'].map(state => ({ state,
      total: state === 'NY' ? 2 : 20, jurisdictions: state === 'NY' ? 1 : 10 })));
    await expect(activity.getByRole('heading', { name: 'All regions: 62 records | 31 jurisdictions', exact: true })).toBeVisible();
    await activity.getByRole('button', { name: 'New York', exact: true }).click();
    await expect(state).toHaveValue('NY');
    await expect(rows.getByRole('listitem')).toHaveCount(1);
    await expect(rows).toContainText('Synthetic NY district 00');
    await expect(rows).toContainText('2 total | 1 undated');
    const catalogueAfter = await request.get(`${api}/v1/investment-areas/metros`, { headers });
    expect(catalogueAfter.status()).toBe(200);
    expect(await catalogueAfter.json(), 'Local permit intake cannot change packaged annual scores').toEqual(catalogue);
    await metro.selectOption(scored.cbsa);
    await expect(research.getByLabel('Research score', { exact: true })).toHaveAttribute('value', String(scored.score));
    await screenshot(page, activity, info, `fourth-state-${viewport.width}`);
    await page.screenshot({ path: info.outputPath(`research-coverage-full-${viewport.width}.png`), fullPage: true });
    expect(await businessState(), 'Read refresh after intake is also nonmutating').toEqual(afterIntake);

    for (const panel of [research, activity]) {
      const customerDOM = await panel.evaluate(element => ({ text: element.textContent,
        attributes: [element, ...element.querySelectorAll('*')].flatMap(node => [...node.attributes]
          .filter(attribute => attribute.name !== 'xmlns').map(attribute => attribute.value)),
      }));
      expect(JSON.stringify(customerDOM)).not.toMatch(privateData);
    }
    // Exercise a genuine auth/org scope change; only explicit auth writes are outside the read journey.
    readJourney = false;
    await signOut(page);
    await registerAndLogin(page, uniqueEmail());
    readJourney = true;
    await page.goto('/signals');
    await expect(metro).toHaveValue('');
    await expect(state).toHaveValue('');
    await expect(research.getByLabel('Research score', { exact: true })).toHaveCount(0);
    await expect(list.getByRole('listitem')).toHaveCount(25);
    await expect(rows).toHaveCount(0);
    await expect(activity.getByRole('heading', { name: 'All regions: 0 records | 0 jurisdictions', exact: true })).toBeVisible();
    await expect(activity).not.toContainText('Synthetic NY district');
    await expect(activity).not.toContainText('Synthetic CA district');
    expect(errors).toEqual([]);
    expect(writes, 'Read routes must never initiate business writes').toEqual([]);
    expect(unexpected, 'All source/model/external traffic blocked; no unexpected attempts').toEqual([]);
    expect(downloads).toEqual([]);
    await info.attach('network-and-scope-checks', { body: JSON.stringify({ errors, writes, unexpected, optional, downloads }), contentType: 'application/json' });
  });
}
