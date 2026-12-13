import { expect, type Page } from '@playwright/test';

const password = 'E2e-observer-password-2026!';

export type E2EUser = {
  username: string;
  email: string;
  password: string;
};

export function e2eUser(scenario: string): E2EUser {
  return {
    username: `e2e_${scenario}_observer`,
    email: `e2e.${scenario}@example.test`,
    password,
  };
}

export async function register(page: Page, user: E2EUser): Promise<void> {
  await page.goto('/accounts/register/');
  await page.getByLabel('Username').fill(user.username);
  await page.getByLabel('Email address').fill(user.email);
  await page.getByLabel('Password', { exact: true }).fill(user.password);
  await page.getByLabel('Password confirmation').fill(user.password);
  await page.getByRole('button', { name: 'Create account' }).click();

  await expect(page).toHaveURL('/accounts/login/');
  await expect(page.getByRole('status')).toHaveText('Your account has been created. You can now sign in.');
}

export async function signIn(page: Page, user: E2EUser): Promise<void> {
  await page.goto('/accounts/login/');
  await page.getByLabel('Username').fill(user.username);
  await page.getByLabel('Password').fill(user.password);
  await page.getByRole('button', { name: 'Sign in' }).click();

  await expect(page).toHaveURL('/accounts/dashboard/');
  await expect(page.getByRole('heading', { name: `Welcome, ${user.username}` })).toBeVisible();
}

export async function registerAndSignIn(page: Page, user: E2EUser): Promise<void> {
  await register(page, user);
  await signIn(page, user);
}

export async function createDraft(page: Page, title: string): Promise<string> {
  await page.goto('/observations/create/');
  await page.getByLabel('Title').fill(title);
  await page.getByLabel('Description').fill(`Synthetic E2E description for ${title}.`);
  await page.getByLabel('Category').selectOption({ label: 'Water Pollution' });
  await page.getByLabel('Observed at').fill('2025-01-15T10:30');
  await page.getByRole('button', { name: 'Save draft' }).click();

  await expect(page.getByRole('heading', { name: title })).toBeVisible();
  await expect(page.getByText('Draft', { exact: true })).toBeVisible();
  return new URL(page.url()).pathname;
}

export async function signOut(page: Page): Promise<void> {
  await page
    .getByRole('navigation', { name: 'Primary navigation' })
    .getByRole('button', { name: 'Sign out' })
    .click();
  await expect(page).toHaveURL('/');
}
