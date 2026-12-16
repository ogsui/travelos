// Local/CI Lighthouse gate for the built public site.
// Runs against `next start` with no backend: the inquiry form is disabled when
// API_BASE_URL is unset, which is the fail-closed production default.
import { spawn } from "node:child_process";
import fs from "node:fs/promises";
import path from "node:path";
import { setTimeout as sleep } from "node:timers/promises";

import { chromium } from "@playwright/test";

const PORT = Number(process.env.LIGHTHOUSE_PORT ?? 3202);
const BASE = `http://127.0.0.1:${PORT}`;
const ROUTES = ["/", "/destinations", "/packages", "/inquiry"];
const CATEGORIES = ["performance", "accessibility", "seo"];
const MIN_SCORE = 0.9;
const REPORT_DIR = path.join(process.cwd(), "lighthouse-report");

async function waitForServer() {
  for (let attempt = 0; attempt < 120; attempt += 1) {
    try {
      const response = await fetch(BASE, { signal: AbortSignal.timeout(1_000) });
      if (response.ok) return;
    } catch {
      // Server is still starting.
    }
    await sleep(500);
  }
  throw new Error(`site did not start at ${BASE}`);
}

function runLighthouse(url, reportPath, env) {
  const cli = path.join(process.cwd(), "node_modules", "lighthouse", "cli", "index.js");
  const args = [
    cli,
    url,
    "--quiet",
    "--only-categories=performance,accessibility,seo",
    // Desktop preset: the shared CI worker's simulated 4x CPU throttle makes
    // mobile TBT swing by seconds between identical runs. Axe covers mobile
    // layout separately; this gate measures the built desktop experience.
    "--preset=desktop",
    "--chrome-flags=--headless --no-sandbox --disable-dev-shm-usage",
    "--output=json",
    `--output-path=${reportPath}`,
  ];
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, args, { env, stdio: "inherit" });
    child.once("error", reject);
    child.once("exit", (code) => {
      if (code === 0) resolve();
      else reject(new Error(`lighthouse exited with ${code} for ${url}`));
    });
  });
}

const server = spawn(
  process.execPath,
  [
    path.join(process.cwd(), "node_modules", "next", "dist", "bin", "next"),
    "start",
    "--hostname",
    "127.0.0.1",
    "--port",
    String(PORT),
  ],
  {
    env: { ...process.env, AI_AGENT: "", OPENCODE_CLIENT: "", NEXT_TELEMETRY_DISABLED: "1" },
    stdio: "inherit",
  },
);

try {
  await waitForServer();
  await fs.mkdir(REPORT_DIR, { recursive: true });
  const env = { ...process.env, CHROME_PATH: chromium.executablePath() };
  const failures = [];

  for (const route of ROUTES) {
    const reportPath = path.join(REPORT_DIR, `${route === "/" ? "home" : route.slice(1)}.json`);
    await runLighthouse(`${BASE}${route}`, reportPath, env);
    const report = JSON.parse(await fs.readFile(reportPath, "utf8"));
    const scores = Object.fromEntries(
      CATEGORIES.map((name) => [name, report.categories[name].score]),
    );
    console.log(`${route}: ${JSON.stringify(scores)}`);
    for (const name of CATEGORIES) {
      if (scores[name] < MIN_SCORE) {
        failures.push(`${route} ${name} ${scores[name]} < ${MIN_SCORE}`);
      }
    }
  }

  if (failures.length > 0) {
    throw new Error(`Lighthouse budget failed:\n${failures.join("\n")}`);
  }
  console.log(`All routes meet the ${MIN_SCORE * 100} budget.`);
} finally {
  server.kill();
}
