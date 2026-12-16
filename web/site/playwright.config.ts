import { defineConfig, devices } from "@playwright/test";

const PORT = Number(process.env.E2E_PORT ?? 3201);
const BASE_URL = `http://127.0.0.1:${PORT}`;

/**
 * The inquiry form posts to a route-intercepted API in the e2e suite. WhatsApp
 * is driven by an env value so the click-to-chat link can be tested without a
 * real number.
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: "list",
  use: {
    baseURL: BASE_URL,
    trace: "on-first-retry",
  },
  projects: [
    { name: "mobile", use: { ...devices["Pixel 7"] } },
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
  ],
  webServer: {
    // A dedicated port keeps a local dev server on 3200 out of the test run.
    command: `npx next dev --hostname 127.0.0.1 --port ${PORT}`,
    url: `${BASE_URL}/`,
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
    env: {
      SITE_URL: BASE_URL,
      WHATSAPP_NUMBER: "910000000000",
      API_BASE_URL: "http://api.test",
      // The test server is not an agent session. Without this, Next.js detects
      // the agent that launched Playwright and stops `next dev` to print its
      // upgrade reminder, so the suite fails with ECONNREFUSED.
      AI_AGENT: "",
      OPENCODE_CLIENT: "",
    },
  },
});
