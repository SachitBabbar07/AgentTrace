import { expect, test } from '@playwright/test';

test('demo overview shows persisted metrics and opens an inspectable waterfall', async ({ page }, info) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible();
  await expect(page.getByText('Synthetic demo')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Model distribution' })).toBeVisible();
  await expect(page.locator('.mix-list').getByText('gpt-4o-mini', { exact: true })).toBeVisible();
  await expect(page.locator('.kpi-value').first()).toHaveText(/^[1-9][0-9,]*$/);
  await page.screenshot({ path: info.outputPath('overview.png') });

  await page.getByRole('link', { name: 'View all traces' }).click();
  await page.getByRole('searchbox', { name: 'Search traces' }).fill('support-assistant');
  await expect(page.locator('tbody tr').first()).toContainText('support-assistant');
  await page.locator('.trace-link').first().click();
  await expect(page.getByRole('heading', { name: 'Span inspector' })).toBeVisible();
  await page.getByRole('button', { name: 'Collapse Retrieve knowledge' }).click();
  await expect(page.getByRole('button', { name: 'Vector search', exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: 'Expand Retrieve knowledge' }).click();
  await page.getByRole('button', { name: 'Vector search', exact: true }).click();
  await page.getByRole('button', { name: 'metadata', exact: true }).click();
  await expect(page.getByText('product-handbook')).toBeVisible();
  await page.screenshot({ path: info.outputPath('trace-inspector.png'), fullPage: true });
});

test('mobile overview fits the viewport and navigation opens', async ({ page }, info) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Recent traces' })).toBeVisible();
  const viewport = await page.evaluate(() => ({
    body: document.body.scrollWidth,
    root: document.documentElement.scrollWidth,
    window: window.innerWidth,
  }));
  expect(viewport.body).toBeLessThanOrEqual(viewport.window);
  expect(viewport.root).toBeLessThanOrEqual(viewport.window);
  await page.screenshot({ path: info.outputPath('overview-mobile.png'), fullPage: true });
  await page.getByRole('button', { name: 'Open navigation' }).click();
  await page.getByRole('link', { name: 'Sessions' }).click();
  await expect(page.getByRole('heading', { name: 'Sessions', exact: true })).toBeVisible();
  await expect(page.locator('tbody tr').first()).toBeVisible();
});

test('demo evaluator runs a local groundedness preview', async ({ page }) => {
  await page.goto('/evaluations');
  await page.getByRole('textbox', { name: 'Output' }).fill('The support desk closes at 5 PM.');
  await page.getByRole('textbox', { name: 'Reference context' }).fill('The support desk closes at 5 PM.');
  await page.getByRole('button', { name: 'Run preview' }).click();
  await expect(page.locator('.result-score')).toHaveText('100.0%');
  await expect(page.locator('.claim-list')).toContainText('supported');
});

test('demo playground compares model responses and displays recorded evaluator scores', async ({ page }) => {
  await page.goto('/playground');
  await expect(page.locator('.model-picker select[name="first_model"]')).toHaveValue('extractive');
  await expect(page.locator('.model-picker select[name="second_model"]')).toHaveValue('keyword-brief');
  await page.getByRole('textbox', { name: 'User prompt' }).fill('The support desk closes at 5 PM. The warranty lasts 24 months.');
  await page.getByLabel('Evaluate each response').selectOption('groundedness');
  await page.getByRole('textbox', { name: 'Reference context' }).fill('The support desk closes at 5 PM.\nThe warranty lasts 24 months.');
  await page.getByRole('button', { name: 'Run comparison' }).click();
  await expect(page.getByRole('heading', { name: 'extractive', exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'keyword-brief', exact: true })).toBeVisible();
  await expect(page.getByText(/Evaluation [0-9].*%/)).toHaveCount(1);
  await expect(page.getByText('Evaluation —', { exact: true })).toBeVisible();
  const keywordResult = page.locator('section.panel').filter({ has: page.getByRole('heading', { name: 'keyword-brief', exact: true }) });
  await expect(keywordResult.getByText(/evidence|reference/i)).toBeVisible();
});

test('demo includes a matched experiment comparison and versioned prompt preview', async ({ page }) => {
  await page.goto('/experiments');
  await page.getByRole('button', { name: 'Support policy · extractive' }).click();
  await page.getByRole('combobox', { name: 'Compare score' }).selectOption('demo-keyword-brief');
  await expect(page.getByText(/regressions in 3 comparable examples/)).toBeVisible();
  await page.getByRole('link', { name: 'Prompts', exact: true }).click();
  await page.getByRole('button', { name: 'Policy-grounded reply' }).click();
  await page.getByRole('textbox', { name: 'Variables (JSON)' }).fill('{"input":"warranty duration"}');
  await page.getByRole('button', { name: 'Render template' }).click();
  await expect(page.getByText('Return the relevant policy sentence for: warranty duration')).toBeVisible();
});

test('user can create a private project and observe a newly ingested trace', async ({ page, request }) => {
  const account = 'playwright+' + crypto.randomUUID().slice(0, 12) + '@example.com';
  await page.goto('/register');
  await page.getByRole('textbox', { name: 'Full name' }).fill('Trace Test');
  await page.getByRole('textbox', { name: 'Email' }).fill(account);
  await page.getByLabel('Password').fill('pw-' + crypto.randomUUID());
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page.getByRole('heading', { name: 'Workspaces', exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Create workspace' }).locator('..').getByRole('textbox', { name: 'Name', exact: true }).fill('Test workspace');
  await page.getByRole('button', { name: 'Create workspace' }).click();
  const project = page.locator('form').filter({ has: page.getByRole('heading', { name: 'New project' }) });
  await project.getByRole('textbox', { name: 'Name', exact: true }).fill('Private observability test');
  await project.getByRole('button', { name: 'Create project' }).click();
  await expect(page.getByRole('link', { name: 'Private observability test', exact: true }).first()).toBeVisible();
  await page.getByRole('link', { name: 'API keys', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'API keys', exact: true })).toBeVisible();
  const keyForm = page.locator('form').filter({ has: page.getByRole('heading', { name: 'New key', exact: true }) });
  await keyForm.getByRole('textbox', { name: 'Name', exact: true }).fill('Playwright integration');
  await keyForm.getByRole('button', { name: 'Create key', exact: true }).click();
  const secret = page.locator('.issued-key code');
  await expect(secret).toHaveText(/\S+/);
  const token = await secret.innerText();
  const now = Date.now();
  const response = await request.post('/api/v1/ingest', {
    headers: { authorization: 'Bearer ' + token },
    data: { events: [{
      event_id: crypto.randomUUID(), schema_version: 1, trace_id: crypto.randomUUID(), span_id: 'browser-smoke-root',
      start_time: new Date(now - 50).toISOString(), end_time: new Date(now).toISOString(), name: 'Browser smoke trace',
      kind: 'agent', status: 'ok', environment: 'development', output: 'Browser verified stored telemetry.',
    }] },
  });
  expect(response.ok(), await response.text()).toBe(true);
  await page.getByRole('link', { name: 'Traces', exact: true }).click();
  await page.getByRole('link', { name: 'Inspect Browser smoke trace' }).click();
  await expect(page.getByRole('heading', { name: 'Browser smoke trace', exact: true, level: 1 })).toBeVisible();
  await expect(page.getByText('Browser verified stored telemetry.')).toBeVisible();
});
