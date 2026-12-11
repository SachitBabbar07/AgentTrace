import { expect, test } from '@playwright/test';

test('closed registration points guests to the public demo', async ({ page }) => {
  await page.route('**/api/auth/capabilities', route => route.fulfill({ json: { registration_enabled: false } }));
  await page.goto('/register');
  await expect(page.getByText(/Public registration is closed/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Create account' })).toHaveCount(0);
  await page.getByRole('link', { name: 'Open demo workspace' }).click();
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible();
});

test('the public workspace loads without a failed session request or console error', async ({ page }) => {
  const failures: string[] = [];
  page.on('console', message => { if (message.type() === 'error') failures.push(message.text()); });
  page.on('pageerror', error => failures.push(error.message));
  const session = page.waitForResponse(response => /\/api\/auth\/(session|me)$/.test(response.url()));
  await page.goto('/');
  const response = await session;
  expect(response.status()).toBe(200);
  expect(await response.json()).toBeNull();
  expect(response.headers()['cache-control']).toContain('no-store');
  await expect(page.getByRole('heading', { name: 'Recent traces' })).toBeVisible();
  expect(failures).toEqual([]);
});

test('mobile navigation holds keyboard focus and restores it when dismissed', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible();
  const open = page.getByRole('button', { name: 'Open navigation' });
  await open.focus();
  await page.keyboard.press('Enter');
  const navigation = page.getByRole('dialog', { name: 'Workspace navigation' });
  const close = navigation.getByRole('button', { name: 'Close navigation' });
  await expect(close).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(navigation.locator('summary')).toBeFocused();
  await navigation.getByRole('link', { name: 'Guest Demo access' }).focus();
  await page.keyboard.press('Tab');
  await expect(navigation.getByRole('link', { name: 'AgentTrace' })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(open).toBeFocused();
  await expect(navigation).toHaveCount(0);
});

test('workspace viewers can inspect the project without seeing write-only actions', async ({ page, request }) => {
  const unique = crypto.randomUUID().slice(0, 12);
  const owner = await request.post('/api/auth/register', { data: { email: `owner+${unique}@example.com`, password: crypto.randomUUID(), name: 'Test owner' } });
  expect(owner.status()).toBe(201);
  const workspace = await request.post('/api/workspaces', { data: { name: 'Read-only workspace' } });
  expect(workspace.status()).toBe(201);
  const { id: workspaceId } = await workspace.json();
  const project = await request.post(`/api/workspaces/${workspaceId}/projects`, { data: { name: 'Read-only project' } });
  expect(project.status()).toBe(201);
  const { id: projectId } = await project.json();
  const email = `viewer+${unique}@example.com`;
  const viewer = await page.request.post('/api/auth/register', { data: { email, password: crypto.randomUUID(), name: 'Test viewer' } });
  expect(viewer.status()).toBe(201);
  const member = await request.put(`/api/workspaces/${workspaceId}/members`, { data: { email, role: 'viewer' } });
  expect(member.ok()).toBe(true);
  await page.addInitScript(id => window.sessionStorage.setItem('agenttrace-project', id), projectId);
  await page.goto('/keys');
  await expect(page.getByRole('heading', { name: 'API keys', exact: true })).toBeVisible();
  await expect(page.getByText('Only workspace owners and administrators can manage API keys.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Create key' })).toHaveCount(0);
  await page.getByRole('link', { name: 'Project settings', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Identity' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Save project' })).toHaveCount(0);
  await page.getByRole('link', { name: 'Datasets', exact: true }).click();
  await expect(page.getByText('No datasets yet')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Create dataset' })).toHaveCount(0);
  await page.getByRole('link', { name: 'Evaluations', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Run preview' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Run evaluation' })).toHaveCount(0);
  await page.getByRole('link', { name: 'Read-only project', exact: true }).click();
  await expect(page.getByText('Your role is viewer.')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Save workspace' })).toHaveCount(0);
});
