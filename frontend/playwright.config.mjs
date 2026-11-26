import { defineConfig, devices } from "@playwright/test";

const API_PORT = process.env.E2E_API_PORT || "8000";
const WEB_PORT = process.env.E2E_WEB_PORT || "3000";

/**
 * Runs the real backend (FastAPI + MySQL) and the production Next.js build, then drives Chrome.
 * Prereqs: MySQL running, backend migrated + seeded (`alembic upgrade head && python -m app.seeds.seed`),
 * frontend built (`npm run build`). Set PW_CHROME_PATH to use a locally installed Chrome.
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  reporter: [["list"], ["html", { open: "never", outputFolder: "playwright-report" }]],
  globalSetup: "./e2e/global-setup.mjs",
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    trace: "retain-on-failure",
    // A click on an element that never appears fails after 15 s with the exact step, instead of using up the test timeout.
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
    screenshot: "only-on-failure",
    launchOptions: process.env.PW_CHROME_PATH ? { executablePath: process.env.PW_CHROME_PATH } : {},
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] }, testIgnore: /mobile\.spec/ },
    { name: "mobile", use: { ...devices["Pixel 7"] }, testMatch: /mobile\.spec/ },
  ],
  webServer: [
    {
      command: `python -m uvicorn app.main:app --port ${API_PORT}`,
      cwd: "../backend",
      url: `http://localhost:${API_PORT}/api/v1/health`,
      env: { RATE_LIMIT_ENABLED: "false" },
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: `npx next start -p ${WEB_PORT}`,
      url: `http://localhost:${WEB_PORT}`,
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
});
