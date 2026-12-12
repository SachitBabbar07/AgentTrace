import { expect, test } from '@playwright/test';

test('closed registration points guests to the public demo', async ({ page }) => {
  await page.route('**/api/auth/capabilities', route => route.fulfill({ json: { registration_enabled: false } }));
  await page.goto('/register');
  await expect(page.getByText(/Public registration is closed/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Create account' })).toHaveCount(0);
  await page.getByRole('link', { name: 'Open demo workspace' }).click();
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'API keys', exact: true }).click();
  await page.getByRole('link', { name: 'Open workspaces' }).click();
  await expect(page.getByRole('link', { name: 'Sign in to manage workspaces' })).toHaveAttribute('href', '/login');
  await expect(page.getByRole('link', { name: 'Create an account' })).toHaveCount(0);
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

test('the overview gives visitors a retry when its hosting gateway is unavailable', async ({ page }) => {
  let unavailable = true;
  await page.route(/\/api\/projects\/demo\/overview\?/, route => unavailable ? route.fulfill({ status: 502, body: 'Bad Gateway' }) : route.continue());
  await page.goto('/');
  await expect(page.getByRole('alert')).toContainText('AgentTrace is temporarily unavailable');
  unavailable = false;
  await page.getByRole('button', { name: 'Retry', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Recent traces' })).toBeVisible();
});

test('visitors can follow a real demo trace and discover the documentation on mobile', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await expect(page.getByText('Synthetic demo', { exact: true })).toBeVisible();
  await page.getByRole('link', { name: 'Product tour' }).click();
  await expect(page.getByText('No account or API key required.')).toBeVisible();
  await expect(page.getByRole('link', { name: 'GitHub', exact: true })).toHaveAttribute('href', 'https://github.com/SachitBabbar07/AgentTrace');
  await page.getByRole('link', { name: 'Inspect a failed run' }).click();
  await expect(page.getByRole('heading', { name: 'Trace explorer' })).toBeVisible();
  await expect(page.getByRole('combobox', { name: 'Status', exact: true })).toHaveValue('error');
  await page.locator('.trace-link').first().click();
  await expect(page.getByRole('heading', { name: 'Span inspector' })).toBeVisible();
  const timeline = page.getByRole('region', { name: 'Trace timeline' });
  expect(await timeline.evaluate(element => element.scrollWidth)).toBe(await timeline.evaluate(element => element.clientWidth));
  await timeline.getByRole('button', { name: 'Generate answer', exact: true }).click();
  await page.getByRole('button', { name: 'error', exact: true }).click();
  await expect(page.locator('.inspector-content')).toContainText('ProviderTimeout');
  await page.getByRole('link', { name: 'Documentation' }).click();
  await expect(page.getByRole('link', { name: 'Full SDK guide' })).toHaveAttribute('href', /github\.com\/SachitBabbar07\/AgentTrace\/blob\/main\/docs\/SDK\.md$/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});

test('the tour opens a synthetic evaluation example with inspectable evidence', async ({ page }) => {
  await page.goto('/about');
  await page.getByRole('link', { name: 'Try an evaluation' }).click();
  await expect(page.getByRole('textbox', { name: 'Output' })).toHaveValue(/accepted for 45 days/);
  await expect(page.getByRole('textbox', { name: 'Reference context' })).toHaveValue(/accepted for 30 days/);
  await page.getByRole('button', { name: 'Run preview' }).click();
  await expect(page.locator('.claim-list')).toContainText(/supported/i);
  await expect(page.locator('.claim-list')).toContainText(/contradicted/i);
  await expect(page.locator('.claim-list')).toContainText(/unverified/i);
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
