import { readFile } from 'node:fs/promises';
import { test, expect } from '@playwright/test';
import { registerAndLogin, uniqueEmail } from './helpers';

for (const width of [1440, 390]) test(`loan watchlist persists independent off-market loans ${width}px`, async ({ page }) => {
  await page.setViewportSize({ width, height: 1000 });
  await page.route('**/*', route => ['localhost', '127.0.0.1'].includes(new URL(route.request().url()).hostname) ? route.continue() : route.abort());
  await registerAndLogin(page, uniqueEmail());
  await page.getByRole('link', { name: /loan maturit/i }).first().click();
  await expect(page.getByRole('heading', { name: 'Loan Maturity Watchlist' })).toBeVisible();
  await page.setViewportSize({ width, height: 1000 });
  await page.getByText('Add loan', { exact: true }).click();
  for (const [field, value] of Object.entries({ address: '100 Synthetic Avenue', state: 'OH', county: 'Franklin', 'parcel id': 'SYNTHETIC-ONLY', 'unit count': '24', 'owner of record': 'Synthetic Owner', lender: 'Synthetic Bank', 'maturity date': '2030-07-01', source: 'Synthetic recorded document 42', 'date checked': '2030-01-01' })) {
    await page.getByLabel(field, { exact: true }).fill(value);
  }
  await page.locator('select[name=property_match]').selectOption('confirmed');
  await page.locator('select[name=source_status]').selectOption('confirmed');
  await page.getByRole('button', { name: 'Save loan', exact: true }).click();
  const loan = page.getByRole('article').filter({ hasText: '100 Synthetic Avenue' });
  await expect(loan).toHaveCount(1);
  await expect(loan).toContainText('Documented');
  await page.reload();
  await expect(loan).toHaveCount(1);
  await expect(loan).toContainText('2030-07-01');
  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export CSV with sources' }).click();
  const download = await downloadPromise;
  const path = await download.path();
  expect(path).toBeTruthy();
  const csv = await readFile(path!, 'utf8');
  expect(csv).toContain('Synthetic recorded document 42');
  expect(csv).toContain('2030-01-01');
  for (let i = 0; i < 2; i++) {
    const imported = page.waitForResponse(r => r.url().endsWith('/loan-watchlist/import') && r.request().method() === 'POST');
    await page.getByLabel('Import CSV', { exact: true }).setInputFiles(path!);
    const response = await imported;
    expect(response.ok()).toBe(true);
    expect(await response.json()).toMatchObject({imported: 0, duplicates: 1, errors: []});
    await expect(loan).toHaveCount(1);
  }
  await loan.getByText('Loan history and updates', { exact: true }).click();
  await loan.getByLabel('Event type').selectOption('extension');
  await loan.getByLabel('New maturity date').fill('2031-01-01');
  await loan.getByLabel('History source').fill('Synthetic extension 43');
  await loan.getByLabel('Date checked', { exact: true }).fill('2030-02-01');
  await loan.getByLabel('Verified evidence and property match').check();
  await loan.getByRole('button', { name: 'Save history' }).click();
  await expect(loan).toContainText('2031-01-01');
  await expect(loan).toContainText('2030-07-01');
  await loan.getByText('Loan history and updates', { exact: true }).click();
  await loan.getByLabel('Event type').selectOption('release');
  await loan.getByLabel('History source').fill('Synthetic release 44');
  await loan.getByLabel('Date checked', { exact: true }).fill('2030-03-01');
  await loan.getByLabel('Verified evidence and property match').check();
  await loan.getByRole('button', { name: 'Save history' }).click();
  await expect(loan).toHaveCount(0);
  await page.getByLabel('Include inactive history').check();
  await expect(loan).toContainText('Synthetic release 44');
  await page.reload();
  await page.getByLabel('Include inactive history').check();
  await expect(loan).toContainText('Inactive');
  await expect(loan).toContainText('Synthetic extension 43');
});
