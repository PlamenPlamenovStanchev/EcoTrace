import { expect, test } from '@playwright/test';

import { createDraft, e2eUser, registerAndSignIn, signOut } from './helpers';

test('creates a valid private draft and shows its persisted title and status', async ({ page }) => {
  await registerAndSignIn(page, e2eUser('draft_create'));
  const title = 'E2E draft creation observation';

  await createDraft(page, title);
  await page.reload();

  await expect(page.getByRole('heading', { name: title })).toBeVisible();
  await expect(page.getByText('Draft', { exact: true })).toBeVisible();
});

test('edits an owned draft and persists the change after reload', async ({ page }) => {
  await registerAndSignIn(page, e2eUser('draft_edit'));
  const originalTitle = 'E2E original draft observation';
  const updatedTitle = 'E2E updated draft observation';

  await createDraft(page, originalTitle);
  await page.getByRole('link', { name: 'Edit draft' }).click();
  await page.getByLabel('Title').fill(updatedTitle);
  await page.getByLabel('Description').fill('Updated synthetic E2E observation description.');
  await page.getByRole('button', { name: 'Save draft' }).click();
  await page.reload();

  await expect(page.getByRole('heading', { name: updatedTitle })).toBeVisible();
  await expect(page.getByText('Updated synthetic E2E observation description.')).toBeVisible();
});

test('deletes an owned draft through the confirmation page', async ({ page }) => {
  await registerAndSignIn(page, e2eUser('draft_delete'));
  const title = 'E2E draft deletion observation';

  await createDraft(page, title);
  await page.getByRole('link', { name: 'Delete draft' }).click();
  await expect(page.getByRole('heading', { name: `Delete ${title}` })).toBeVisible();
  await page.getByRole('button', { name: 'Delete draft permanently' }).click();

  await expect(page).toHaveURL('/observations/my/');
  await expect(page.getByRole('heading', { name: 'No observations yet' })).toBeVisible();
  await expect(page.getByText(title)).not.toBeVisible();
});

test('prevents a different observer from accessing a private draft detail, edit, or delete route', async ({ page }) => {
  await registerAndSignIn(page, e2eUser('draft_owner'));
  const detailPath = await createDraft(page, 'E2E foreign-access protected draft');
  await signOut(page);
  await registerAndSignIn(page, e2eUser('foreign_observer'));

  for (const path of [detailPath, `${detailPath}edit/`, `${detailPath}delete/`]) {
    const response = await page.goto(path);

    expect(response).not.toBeNull();
    expect(response?.status()).toBe(404);
  }
});
