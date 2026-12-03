import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test } from '@playwright/test';

// Full user flow: pick → crop → analyze → result. Works against the MSW mock
// (npm run dev:mock) and a real ld-srv + worker (the fake worker answers in ~10 s).
const leafPhoto = path.join(path.dirname(fileURLToPath(import.meta.url)), 'fixtures', 'leaf.jpg');
const DISCLAIMER =
  'This result is for reference only and does not replace a consultation with an agronomist.';

test('diagnoses an uploaded leaf photo', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'How to take a good photo' })).toBeVisible();

  await page.getByTestId('photo-input').setInputFiles(leafPhoto);
  await expect(page.getByText('The selection will be sent as a 512×512 px JPEG.')).toBeVisible();

  await page.getByRole('button', { name: 'Analyze' }).click();
  await expect(page).toHaveURL(/\/result\/[0-9a-f-]{36}$/);
  await expect(page.getByRole('img', { name: 'The photo you sent' })).toBeVisible();

  await expect(page.getByText(DISCLAIMER)).toBeVisible({ timeout: 30_000 });
  const resultUrl = page.url();
  await page.getByRole('link', { name: 'Check another leaf' }).click();
  await expect(page.getByRole('button', { name: 'Choose photo' })).toBeVisible();

  // The check is in history (localStorage), with its thumbnail and final status.
  await page.getByRole('link', { name: 'History' }).click();
  await expect(page.getByRole('heading', { name: 'History' })).toBeVisible();
  const row = page.getByRole('listitem').first();
  await expect(row.locator('img')).toBeVisible();
  await expect(row).not.toContainText('Still processing');
  await row.getByRole('link').click();
  await expect(page).toHaveURL(resultUrl);
});

test('lists supported crops', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('link', { name: 'Crops' }).click();
  await expect(page.getByRole('heading', { name: 'Supported crops' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Tomato' })).toBeVisible();
});
