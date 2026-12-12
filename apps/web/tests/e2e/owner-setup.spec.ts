import { expect, test } from '@playwright/test';

test('owner setup masks its code and gives recoverable form errors', async ({ page }) => {
  await page.goto('/setup');
  await expect(page.getByRole('heading', { name: 'Set up owner access' })).toBeVisible();
  const code = page.getByLabel('Setup code', { exact: true });
  await expect(code).toHaveAttribute('type', 'password');
  await code.fill('A'.repeat(43));
  await page.getByLabel('Display name', { exact: true }).fill('Browser test');
  await page.getByLabel('Email', { exact: true }).fill('owner-setup-browser@example.com');
  const password = crypto.randomUUID();
  const confirmation = page.getByLabel('Confirm password', { exact: true });
  await page.getByLabel('New password', { exact: true }).fill(password);
  await confirmation.fill(crypto.randomUUID());

  const submit = page.getByRole('button', { name: 'Create owner account', exact: true });
  await submit.click();
  await expect(page.getByRole('alert')).toContainText('The two passwords must match.');

  await confirmation.fill(password);
  await submit.click();
  await expect(page.getByRole('alert')).toContainText('The owner setup code is invalid, expired, or already used.');
  await expect(submit).toBeEnabled();
  await page.getByRole('link', { name: 'Already have an account? Sign in', exact: true }).click();
  await expect(page).toHaveURL(/\/login$/);
});
