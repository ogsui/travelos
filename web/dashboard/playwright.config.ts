import { defineConfig, devices } from "@playwright/test";

const PORT = Number(process.env.E2E_PORT ?? 3100);
const BASE_URL = `http://127.0.0.1:${PORT}`;

/**
 * The dashboard needs no database for this slice's smoke test: the login page
 * is public and an unauthenticated request fails closed. Full approval flows
 * get their own specs as later slices land.
 */
export default defineConfig({
  testDir: "./e2e",
  testIgnore: ["flows/**"],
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
    // Use a dedicated port so a local dev server on 3000 is never mistaken for
    // the app under test.
    // Bind IPv4 explicitly: `localhost` can resolve to ::1 on Windows, which the
    // 127.0.0.1 readiness check and the test cookies do not reach.
    command: `npx next dev --hostname 127.0.0.1 --port ${PORT}`,
    url: `${BASE_URL}/login`,
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
    // No API is running in this slice's smoke test; the app must fail closed.
    env: {
      API_BASE_URL: "http://127.0.0.1:9",
      // The test server is not an agent session. Without this, Next.js detects
      // the agent that launched Playwright and stops `next dev` to print its
      // upgrade reminder, so the suite fails with ECONNREFUSED.
      AI_AGENT: "",
      OPENCODE_CLIENT: "",
    },
  },
});
