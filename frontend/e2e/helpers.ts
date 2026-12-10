import { expect, type Page } from '@playwright/test';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const PHOTO = path.join(path.dirname(fileURLToPath(import.meta.url)), 'fixtures', 'photo.jpg');
export const PASSWORD = 'e2e-Pass-1234';

/** A fresh SA mobile number per run, so journeys never collide with real people or each other. */
export function freshPhone(): string {
  return '06' + String(Math.floor(Math.random() * 1e8)).padStart(8, '0');
}

/** The app speaks through alert()/confirm(): accept them and remember what they said. */
export function collectDialogs(page: Page): string[] {
  const seen: string[] = [];
  page.on('dialog', dialog => {
    seen.push(dialog.message());
    void dialog.accept();
  });
  return seen;
}

/**
 * Mark the account this journey registers as a test account, so the API erases it two
 * hours later even if the journey crashes before its own clean-up. The secret goes only
 * to the app's own register call (never to map tiles or other hosts), and only when
 * E2E_SECRET is set; without it the account is normal and `afterEach` deletes it.
 */
export async function markAsTestAccount(page: Page) {
  const secret = process.env.E2E_SECRET;
  if (!secret) return;
  await page.route('**/api/auth/register', route =>
    route.continue({ headers: { ...route.request().headers(), 'x-bhubezi-e2e': secret } }),
  );
}

/** Onboarding from the role screen up to (but not including) the selfie submit. */
export async function registerDetails(page: Page, role: 'PASSENGER' | 'DRIVER' | 'MARSHAL', phone: string) {
  await markAsTestAccount(page);
  await page.goto('/');
  await expect(page.getByText('WHO ARE YOU?')).toBeVisible();
  await page.getByRole('button', { name: new RegExp(`^${role}`) }).click();
  await page.getByLabel('Full name').fill(`E2E ${role}`);
  await page.getByLabel('Age').fill('30');
  await page.getByLabel('Gender').selectOption('FEMALE');
  await page.getByLabel('Phone number').fill(phone);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: /^NEXT/ }).click();
  await page.getByLabel('Take a selfie').setInputFiles(PHOTO);
  await expect(page.getByAltText('Your selfie')).toBeVisible();
}

/** New passengers and drivers open on their role guide (marshals have none); step through it. */
export async function closeGuide(page: Page) {
  const next = page.getByRole('button', { name: /NEXT STEP|I'M READY|LET'S DRIVE/ });
  await expect(next).toBeVisible();
  while (await next.isVisible()) {
    await next.click();
  }
}

/** Remove the account a journey created, so test runs leave nothing behind. */
export async function deleteOwnAccount(page: Page) {
  const token = await page.evaluate(() => localStorage.getItem('bhubezi_token')).catch(() => null);
  if (!token) return;
  const res = await page.request.delete('/api/auth/me', {
    data: { password: PASSWORD },
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(res.status(), 'test account deleted').toBe(200);
}
