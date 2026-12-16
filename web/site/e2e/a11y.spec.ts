import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

const AXE = path.join(process.cwd(), "node_modules", "axe-core", "axe.min.js");
const CONSENT_KEY = "travelos.site.consent.v1";

type AxeViolation = { id: string; impact: string | null; help: string };

async function expectAccessible(page: Page, route: string): Promise<void> {
  await page.goto(route);
  await page.addScriptTag({ path: AXE });

  const result = await page.evaluate(async (): Promise<{ violations: AxeViolation[] }> => {
    const axe = (
      window as unknown as {
        axe?: { run: () => Promise<{ violations: AxeViolation[] }> };
      }
    ).axe;
    if (!axe) {
      throw new Error("axe-core did not load");
    }
    return axe.run();
  });

  const blocking = result.violations.filter(
    (item) => item.impact === "critical" || item.impact === "serious",
  );
  expect(blocking.map((item) => `${item.id}: ${item.help}`), `${route} accessibility`).toEqual([]);
}

test.describe("public site accessibility", () => {
  test("key pages have no serious axe violations", async ({ page }) => {
    await page.addInitScript((key: string) => {
      window.localStorage.setItem(key, "denied");
    }, CONSENT_KEY);

    for (const route of [
      "/",
      "/destinations",
      "/destinations/placeholder-beach",
      "/packages",
      "/packages/placeholder-beach-4n",
      "/inquiry",
      "/privacy",
    ]) {
      await expectAccessible(page, route);
    }
  });
});
