import { expect, test } from '@playwright/test';
import { closeGuide, collectDialogs, deleteOwnAccount, freshPhone, PASSWORD, PHOTO, registerDetails } from './helpers';

// Journeys run against real deployments: every account they create is deleted afterwards.
test.afterEach(async ({ page }) => {
  await deleteOwnAccount(page);
});

test('passenger: register, ping a taxi, cancel, sign out and sign back in', async ({ page }) => {
  const dialogs = collectDialogs(page);
  const phone = freshPhone();

  await registerDetails(page, 'PASSENGER', phone);
  await page.getByRole('button', { name: 'FINALIZE ACCOUNT' }).click();
  await closeGuide(page);

  // Ping from the first rank to the first destination.
  await page.locator('select').filter({ hasText: /RANK IN/ }).first().selectOption({ index: 1 });
  await page.locator('select').filter({ hasText: /RANK IN/ }).nth(1).selectOption({ index: 2 });
  await page.getByRole('button', { name: /PING JOZI NETWORK/ }).click();
  await expect(page.getByText('FLEET SIGNALED')).toBeVisible();

  // The ping survives a reload: it lives on the server, not in the tab.
  await page.reload();
  await expect(page.getByText('FLEET SIGNALED')).toBeVisible();

  await page.getByRole('button', { name: 'CANCEL REQUEST' }).click();
  await expect(page.getByRole('button', { name: /PING JOZI NETWORK/ })).toBeVisible();

  // The Tavern and the leaderboard load from the server.
  await page.getByRole('button', { name: /TAVERN/ }).click();
  await expect(page.getByPlaceholder(/share the gossip/)).toBeVisible();
  await page.getByRole('button', { name: /RANKS/ }).click();
  await expect(page.getByText('HALL OF FAME')).toBeVisible();

  await page.getByRole('button', { name: 'Log out' }).click();
  await expect(page.getByText('WHO ARE YOU?')).toBeVisible();
  await page.getByRole('button', { name: /SIGN IN/ }).click();
  await page.getByPlaceholder('PHONE (071 234 5678)').fill(phone);
  await page.getByPlaceholder('PASSWORD', { exact: true }).fill(PASSWORD);
  await page.getByRole('button', { name: /^SIGN IN/ }).click();
  await expect(page.getByRole('button', { name: /PING JOZI NETWORK/ })).toBeVisible();

  expect(dialogs.filter(d => /went wrong|error|failed/i.test(d))).toEqual([]);
});

test('driver: register with a taxi and wait for marshal verification', async ({ page }) => {
  const dialogs = collectDialogs(page);

  await registerDetails(page, 'DRIVER', freshPhone());
  await page.getByRole('button', { name: 'NEXT: VEHICLE' }).click();
  await page.getByLabel('Taxi brand').fill('TOYOTA QUANTUM');
  await page.getByLabel('Taxi colour').fill('WHITE');
  await page.getByRole('button', { name: 'NEXT: TAXI PHOTOS' }).click();
  await page.getByLabel('Taxi front view photo').setInputFiles(PHOTO);
  await page.getByLabel('Taxi side view photo').setInputFiles(PHOTO);
  await page.getByRole('button', { name: 'VERIFY LE TRAANSIE LAMI' }).click();
  await expect(page.getByText('SHO! WE LIVE.')).toBeVisible();
  await page.getByRole('button', { name: /OPEN DASHBOARD/ }).click();
  await closeGuide(page);

  // A new driver is held until a marshal approves the selfie.
  await expect(page.getByText('VERIFICATION PENDING')).toBeVisible();
  await expect(page.getByRole('button', { name: /START TRIP/ })).toBeVisible();
  await expect(page.getByRole('button', { name: /POST MY CLEAN TRAANSIE/ })).toBeVisible();

  expect(dialogs.filter(d => /went wrong|error|failed/i.test(d))).toEqual([]);
});

test('marshal: register and update a rank status', async ({ page }) => {
  const dialogs = collectDialogs(page);

  await registerDetails(page, 'MARSHAL', freshPhone());
  await page.getByRole('button', { name: 'FINALIZE ACCOUNT' }).click();

  // A new marshal needs vouches from drivers before counting as legitimate.
  await expect(page.getByText('LEGITIMACY PENDING')).toBeVisible();
  await expect(page.getByText('UPDATE RANK STATUS')).toBeVisible();
  await page.locator('select').filter({ hasText: /SELECT RANK IN/ }).selectOption({ index: 1 });
  await page.getByRole('button', { name: /UPDATE STATUS/ }).click();
  await expect.poll(() => dialogs.some(d => d.includes('Rank status updated'))).toBe(true);
});
