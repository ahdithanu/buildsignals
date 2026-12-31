import { test, expect } from "@playwright/test";
const webURL = `http://localhost:${process.env.E2E_WEB_PORT || 8080}`;

import { PASSWORD, uniqueEmail, registerAndLogin, signOut } from "./helpers";

/**
 * Auth happy paths. The most stable E2E — the login/register forms use
 * fixed element ids (#email, #password, #fullName, #orgName) so these
 * selectors should survive restyling.
 *
 * Existing authentication assertions are retained while the first private
 * workspace destination is now guided setup rather than the coverage dashboard.
 */

test("register lands on authenticated workspace setup", async ({ page }) => {
  await registerAndLogin(page, uniqueEmail());
  await expect(
    page.getByRole("heading", { name: "Set up your workspace" }).first(),
  ).toBeVisible();
});

test("log out then log back in", async ({ page }) => {
  const email = uniqueEmail();
  await registerAndLogin(page, email);

  await signOut(page);

  await page.locator("#email").fill(email);
  await page.locator("#password").fill(PASSWORD);
  await page.getByRole("button", { name: /sign in/i }).click();

  await expect(page).toHaveURL(`${webURL}/`);
  await expect(
    page.getByRole("heading", { name: "Set up your workspace" }).first(),
  ).toBeVisible();
});

test("bad password is rejected", async ({ page }) => {
  const email = uniqueEmail();
  await registerAndLogin(page, email);
  await signOut(page);

  await page.locator("#email").fill(email);
  await page.locator("#password").fill("wrong-password");
  await page.getByRole("button", { name: /sign in/i }).click();

  // Should stay on /login. Exact error copy may need adjusting on first run;
  // the URL assertion is the stable part.
  await expect(page).toHaveURL(/\/login$/);
});

test('unnamed workspace survives reload, duplicate signup and a new login', async ({ page }) => {
  const pageErrors: string[] = [];
  page.on('pageerror', error => pageErrors.push(error.message));
  const email = uniqueEmail();
  await page.goto('/register');
  await page.locator('#fullName').fill('Lifecycle Reviewer');
  await page.locator('#email').fill(email);
  await page.locator('#password').fill(PASSWORD);
  const registered = page.waitForResponse(response => response.url().endsWith('/v1/auth/register') && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Create account', exact: true }).click();
  const response = await registered;
  expect(response.status()).toBe(201);
  const identity = await response.json();
  expect(identity.role).toBe('admin');
  await expect(page).toHaveURL(`${webURL}/`);
  await expect(page.getByRole('heading', { name: 'Set up your workspace', exact: true })).toBeVisible();

  const restored = page.waitForResponse(response => response.url().endsWith('/v1/auth/refresh') && response.request().method() === 'POST');
  await page.reload();
  const refreshResponse = await restored;
  expect(refreshResponse.status()).toBe(200);
  expect(await refreshResponse.json()).toMatchObject({ user_id: identity.user_id, organization_id: identity.organization_id, role: 'admin' });
  await expect(page.getByRole('heading', { name: 'Set up your workspace', exact: true })).toBeVisible();
  await signOut(page);

  await page.getByRole('link', { name: 'Create account', exact: true }).click();
  await page.locator('#fullName').fill('Duplicate Reviewer');
  await page.locator('#email').fill(email);
  await page.locator('#password').fill(PASSWORD);
  const duplicate = page.waitForResponse(response => response.url().endsWith('/v1/auth/register') && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Create account', exact: true }).click();
  expect((await duplicate).status()).toBe(409);
  await expect(page.getByRole('alert')).toContainText(/already registered/i);
  await expect(page.getByRole('button', { name: 'Create account', exact: true })).toBeEnabled();
  await page.goto('/login');
  await page.locator('#email').fill(email);
  await page.locator('#password').fill(PASSWORD);
  const signedIn = page.waitForResponse(response => response.url().endsWith('/v1/auth/login') && response.request().method() === 'POST');
  await page.getByRole('button', { name: 'Sign in', exact: true }).click();
  const loginResponse = await signedIn;
  expect(loginResponse.status()).toBe(200);
  expect(await loginResponse.json()).toMatchObject({ user_id: identity.user_id, organization_id: identity.organization_id, role: 'admin' });
  await expect(page.getByRole('heading', { name: 'Set up your workspace', exact: true })).toBeVisible();
  expect(pageErrors).toEqual([]);
});
