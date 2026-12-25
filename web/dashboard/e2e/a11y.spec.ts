import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

const AXE = path.join(process.cwd(), "node_modules", "axe-core", "axe.min.js");
const SESSION_COOKIE = "travelos_dashboard_session";
const REVIEW_ID = "01940000-0000-7000-8000-000000000001";

type AxeViolation = { id: string; impact: string | null; help: string };

async function expectAccessible(page: Page, route: string, signedIn: boolean): Promise<void> {
  if (signedIn) {
    await page.context().addCookies([
      { name: SESSION_COOKIE, value: "synthetic-a11y-token", url: "http://127.0.0.1:3100" },
    ]);
  }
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

test.describe("accessibility", () => {
  test("the sign-in form has no serious axe violations", async ({ page }) => {
    await expectAccessible(page, "/login", false);
  });

  test("the fail-closed shell and queue have no serious axe violations", async ({ page }) => {
    await expectAccessible(page, "/", true);
    await expectAccessible(page, "/approvals", true);
  });

  test("inbox, review and controls have no serious axe violations", async ({ page }) => {
    await expectAccessible(page, "/inbox", true);
    await expectAccessible(page, `/approvals/${REVIEW_ID}`, true);
    await expectAccessible(page, "/controls", true);
    await expectAccessible(page, "/ads", true);
    await expectAccessible(page, "/analytics", true);
    await expectAccessible(page, "/shadow", true);
    await expectAccessible(page, "/pilot", true);
    await expectAccessible(page, "/operations", true);
  });
});
