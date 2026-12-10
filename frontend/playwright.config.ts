import { defineConfig } from '@playwright/test';

// Journeys run against a deployed Bhubezi (they create real accounts):
//   BHUBEZI_URL=https://<preview>.vercel.app npm run e2e
const baseURL = process.env.BHUBEZI_URL;
if (!baseURL) throw new Error('Set BHUBEZI_URL to the deployment to test.');
// A protected Vercel preview: pass its "Protection Bypass for Automation" secret.
const bypass = process.env.VERCEL_AUTOMATION_BYPASS_SECRET;

export default defineConfig({
  testDir: './e2e',
  timeout: 60_000,
  expect: { timeout: 15_000 },
  retries: 0,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL,
    extraHTTPHeaders: bypass ? { 'x-vercel-protection-bypass': bypass, 'x-vercel-set-bypass-cookie': 'true' } : undefined,
    viewport: { width: 375, height: 812 },
    isMobile: true,
    hasTouch: true,
    trace: 'off',
    permissions: ['geolocation'],
    geolocation: { latitude: -26.2041, longitude: 28.0473 }, // Johannesburg CBD
  },
});
