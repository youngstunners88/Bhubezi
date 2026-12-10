// Screenshot the protected screens of one Bhubezi build at 375×812.
//
//   node ops/scripts/design-capture.mjs --build original|current --url http://127.0.0.1:4310 \
//        --fixtures <fixtures.json> --out <folder>
//
// Called by design_check.py, which serves both builds and compares the images.
// Both builds see the same data, clock and randomness:
//   - the original (app/ at deff43b) keeps its demo data in memory, so it is onboarded
//     through its own screens as "Thabo";
//   - the current app gets the same people, posts and questions from a mocked /api.
// Every request that leaves 127.0.0.1 is blocked, so map tiles and avatars never load.
import { createRequire } from 'node:module';
import { mkdirSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
// Playwright comes from frontend/node_modules, so this works wherever `npm ci` has run there.
const { chromium } = createRequire(path.join(root, 'frontend', 'package.json'))('@playwright/test');

const args = Object.fromEntries(
  process.argv.slice(2).reduce((pairs, arg, i, all) => (arg.startsWith('--') ? [...pairs, [arg.slice(2), all[i + 1]]] : pairs), []),
);
const build = args.build;
if (!['original', 'current'].includes(build) || !args.url || !args.fixtures || !args.out) {
  console.error('usage: design-capture.mjs --build original|current --url <url> --fixtures <json> --out <dir>');
  process.exit(2);
}
const fixtures = JSON.parse(readFileSync(args.fixtures, 'utf8'));
const only = args.only ? new Set(args.only.split(',')) : null;
mkdirSync(args.out, { recursive: true });

const NAME = fixtures.name; // "Thabo"

// ---------------------------------------------------------------- helpers

async function newPage(browser, snapshotForRole) {
  const context = await browser.newContext({
    baseURL: args.url,
    viewport: { width: 375, height: 812 },
    deviceScaleFactor: 1,
    isMobile: true,
    hasTouch: true,
    locale: 'en-ZA',
    timezoneId: 'Africa/Johannesburg',
    serviceWorkers: 'block',
    reducedMotion: 'no-preference',
  });
  const page = await context.newPage();
  await page.clock.setFixedTime(new Date(fixtures.now));
  // Same "random" everywhere: 0.3 keeps the original's traffic on MODERATE (its first value).
  await page.addInitScript(() => {
    Math.random = () => 0.3;
  });
  if (build === 'current' && snapshotForRole) {
    await page.addInitScript(() => localStorage.setItem('bhubezi_token', 'design-check'));
  }
  const unexpected = [];
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.pathname.startsWith('/api/')) {
      if (build === 'original') return route.abort();
      if (url.pathname === '/api/snapshot') {
        const body = { ...fixtures.snapshot, me: snapshotForRole ? fixtures.me[snapshotForRole] : null };
        return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
      }
      if (url.pathname === '/api/auth/checkin') return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
      unexpected.push(`${route.request().method()} ${url.pathname}`);
      return route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
    }
    if (url.hostname === '127.0.0.1' || url.hostname === 'localhost') return route.continue();
    // The original loads Leaflet 1.9.4 from unpkg; the current app bundles the same version.
    // Serve the original the identical files from frontend/node_modules (its SRI hashes match),
    // so both maps render the same way with no network.
    const leaflet = url.hostname === 'unpkg.com' && url.pathname.match(/^\/leaflet@1\.9\.4\/dist\/(leaflet\.(?:js|css))$/);
    if (leaflet) {
      return route.fulfill({
        status: 200,
        contentType: leaflet[1].endsWith('.js') ? 'application/javascript' : 'text/css',
        headers: { 'Access-Control-Allow-Origin': '*' },
        body: readFileSync(path.join(root, 'frontend', 'node_modules', 'leaflet', 'dist', leaflet[1])),
      });
    }
    return route.abort();
  });
  return { page, context, unexpected };
}

/** The original app: onboard through its screens, exactly as a new user would. */
async function onboardOriginal(page, role) {
  await page.getByText('WHO ARE YOU?').waitFor();
  await page.getByRole('button', { name: new RegExp(`^${role}`) }).click();
  await page.getByPlaceholder('FULL NAME').fill(NAME);
  await page.getByPlaceholder('AGE').fill('30');
  await page.locator('select').selectOption('FEMALE');
  await page.getByRole('button', { name: /^NEXT/ }).click();
  await page.getByRole('button', { name: 'TAKE PHOTO' }).click();
  if (role === 'DRIVER') {
    await page.getByRole('button', { name: 'NEXT: VEHICLE' }).click();
    await page.getByPlaceholder(/BRAND/).fill(fixtures.vehicle.brand);
    await page.getByPlaceholder('TAXI COLOR').fill(fixtures.vehicle.color);
    await page.getByRole('button', { name: 'NEXT: TAXI PHOTOS' }).click();
    // Front, then side: each click fills the first empty photo slot.
    await page.locator('.aspect-square button').first().click();
    await page.locator('.aspect-square button').first().click();
    await page.getByRole('button', { name: 'VERIFY LE TRAANSIE LAMI' }).click();
    await page.getByRole('button', { name: /OPEN DASHBOARD/ }).click({ timeout: 10_000 });
  } else {
    await page.getByRole('button', { name: 'FINALIZE ACCOUNT' }).click();
  }
  // Passengers and drivers open on their role guide; step through it.
  if (role !== 'MARSHAL') {
    const next = page.getByRole('button', { name: /NEXT STEP|I'M READY|LET'S DRIVE/ });
    await next.first().waitFor();
    while (await next.first().isVisible()) await next.first().click();
  }
}

async function openAs(page, role) {
  await page.goto('/');
  if (build === 'original') await onboardOriginal(page, role);
}

async function settle(page) {
  await page.evaluate(() => document.fonts.ready);
  await page.waitForLoadState('networkidle').catch(() => undefined);
  await page.waitForTimeout(900); // entrance animations (≤ 0.7 s) finish
}

// ---------------------------------------------------------------- screens

const screens = [
  {
    name: 'onboarding-1',
    role: null,
    go: async page => {
      await page.goto('/');
      await page.getByText('WHO ARE YOU?').waitFor();
    },
  },
  {
    name: 'onboarding-2',
    role: null,
    go: async page => {
      await page.goto('/');
      await page.getByRole('button', { name: /^PASSENGER/ }).click();
      await page.getByText('WOZA NABANGANE BAKHO').waitFor();
    },
  },
  {
    name: 'passenger',
    role: 'PASSENGER',
    go: async page => {
      await openAs(page, 'PASSENGER');
      await page.getByText('OTHER TAXIS NEARBY').waitFor();
    },
  },
  {
    name: 'driver',
    role: 'DRIVER',
    go: async page => {
      await openAs(page, 'DRIVER');
      await page.getByRole('button', { name: /START TRIP/ }).waitFor();
    },
  },
  {
    name: 'marshal',
    role: 'MARSHAL',
    go: async page => {
      await openAs(page, 'MARSHAL');
      await page.getByText('UPDATE RANK STATUS').waitFor();
    },
  },
  {
    name: 'tavern',
    role: 'PASSENGER',
    go: async page => {
      await openAs(page, 'PASSENGER');
      await page.getByRole('button', { name: /TAVERN/ }).click();
      await page.getByText('JoziKing').first().waitFor();
    },
  },
  {
    name: 'leaderboard',
    role: 'PASSENGER',
    go: async page => {
      await openAs(page, 'PASSENGER');
      await page.getByRole('button', { name: /RANKS/ }).click();
      await page.getByText('HALL OF FAME').waitFor();
    },
  },
  {
    name: 'feedback',
    role: 'PASSENGER',
    go: async page => {
      await openAs(page, 'PASSENGER');
      await page.locator('header button').first().click();
      await page.getByText('BHUBEZI BACKEND').waitFor();
    },
  },
];

const browser = await chromium.launch();
let failed = false;
for (const screen of screens) {
  if (only && !only.has(screen.name)) continue;
  const { page, context, unexpected } = await newPage(browser, screen.role && screen.role.toLowerCase());
  page.setDefaultTimeout(15_000);
  try {
    await screen.go(page);
    await settle(page);
    const file = path.join(args.out, `${screen.name}.png`);
    await page.screenshot({ path: file, animations: 'disabled', caret: 'hide' });
    console.log(`captured ${build} ${screen.name}${unexpected.length ? `  (unmocked: ${unexpected.join(', ')})` : ''}`);
  } catch (error) {
    failed = true;
    console.error(`FAILED ${build} ${screen.name}: ${error.message.split('\n')[0]}`);
    await page.screenshot({ path: path.join(args.out, `${screen.name}.error.png`) }).catch(() => undefined);
  } finally {
    await context.close();
  }
}
await browser.close();
process.exit(failed ? 1 : 0);
