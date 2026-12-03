import { expect, test } from '@playwright/test';

test('app shell loads', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('link', { name: 'Plant Leaf Diagnosis' })).toBeVisible();
});

test('backend is reachable through the /api proxy', async ({ request }) => {
  const res = await request.get('/api/v1/model');
  expect(res.ok()).toBeTruthy();
  const body = (await res.json()) as { input?: { sizes?: string[] } };
  expect(body.input?.sizes?.length).toBeGreaterThan(0);
});
