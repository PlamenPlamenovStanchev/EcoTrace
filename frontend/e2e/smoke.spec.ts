import { expect, test } from '@playwright/test';

test('anonymous visitor can open the homepage', async ({ page }) => {
  await page.goto('/');

  await expect(page).toHaveTitle(/EcoTrace/);
  await expect(page.getByRole('heading', { name: 'Notice nature. Share responsibly.' })).toBeVisible();
});

test('public navigation reaches the about page', async ({ page }) => {
  await page.goto('/');
  await page
    .getByRole('navigation', { name: 'Primary navigation' })
    .getByRole('link', { name: 'About', exact: true })
    .click();

  await expect(page).toHaveURL('/about/');
  await expect(page.getByRole('heading', { name: 'Shared attention for local environments' })).toBeVisible();
});

test('login renders the username and password form', async ({ page }) => {
  await page.goto('/accounts/login/');

  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
  await expect(page.getByLabel('Username')).toBeVisible();
  await expect(page.getByLabel('Password')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible();
});

test('anonymous dashboard access redirects to login', async ({ page }) => {
  await page.goto('/accounts/dashboard/');

  await expect(page).toHaveURL((url) => (
    url.origin === 'http://127.0.0.1:8014'
    && url.pathname === '/accounts/login/'
    && url.searchParams.get('next') === '/accounts/dashboard/'
  ));
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible();
});
