import { expect, test } from '@playwright/test';

import { e2eUser, register, registerAndSignIn, signIn, signOut } from './helpers';

test('registers a new observer through the registration form', async ({ page }) => {
  await register(page, e2eUser('registration'));
});

test('signs in with valid synthetic credentials and reaches the dashboard', async ({ page }) => {
  const user = e2eUser('valid_login');

  await register(page, user);
  await signIn(page, user);
});

test('rejects invalid login credentials with visible feedback', async ({ page }) => {
  await page.goto('/accounts/login/');
  await page.getByLabel('Username').fill('e2e_unknown_observer');
  await page.getByLabel('Password').fill('not-the-correct-password');
  await page.getByRole('button', { name: 'Sign in' }).click();

  await expect(page).toHaveURL('/accounts/login/');
  await expect(page.getByRole('alert')).toContainText('Please enter a correct username and password');
});

test('signs out through the UI and restores dashboard authentication protection', async ({ page }) => {
  await registerAndSignIn(page, e2eUser('signout'));
  await signOut(page);

  await page.goto('/accounts/dashboard/');
  await expect(page).toHaveURL((url) => (
    url.origin === 'http://127.0.0.1:8014'
    && url.pathname === '/accounts/login/'
    && url.searchParams.get('next') === '/accounts/dashboard/'
  ));
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
});
