import { defineConfig, devices } from "@playwright/test";

const PORT = Number(process.env.FLOWS_PORT ?? 3103);
const MOCK_PORT = Number(process.env.MOCK_API_PORT ?? 3200);
const BASE = `http://127.0.0.1:${PORT}`;

/** Full workflow suite: real dashboard, in-memory API stub, no external calls. */
export default defineConfig({
  testDir: "./e2e/flows",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: "list",
  use: { baseURL: BASE, trace: "on-first-retry" },
  projects: [{ name: "desktop", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "node e2e/mock-api.mjs",
      url: `http://127.0.0.1:${MOCK_PORT}/health`,
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
      env: {
        ...(process.env as Record<string, string>),
        MOCK_API_PORT: String(MOCK_PORT),
      },
    },
    {
      command: `npx next dev --hostname 127.0.0.1 --port ${PORT}`,
      url: `${BASE}/login`,
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
      env: {
        ...(process.env as Record<string, string>),
        API_BASE_URL: `http://127.0.0.1:${MOCK_PORT}`,
        AI_AGENT: "",
        OPENCODE_CLIENT: "",
      },
    },
  ],
});
