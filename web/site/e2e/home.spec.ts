import { expect, test, type Page } from "@playwright/test";

const CONSENT_KEY = "travelos.site.consent.v1";

async function hideConsent(page: Page): Promise<void> {
  await page.addInitScript((key: string) => {
    window.localStorage.setItem(key, "denied");
  }, CONSENT_KEY);
}

test.describe("public site", () => {
  test("home renders the hero, navigation and WhatsApp click-to-chat", async ({ page }) => {
    await hideConsent(page);
    await page.goto("/");

    await expect(page.getByRole("heading", { level: 1 })).toContainText("Family holidays");
    await expect(page.getByRole("link", { name: "Destinations", exact: true })).toBeVisible();

    const whatsapp = page.getByRole("link", { name: "Chat on WhatsApp" }).first();
    await expect(whatsapp).toHaveAttribute("href", /^https:\/\/wa\.me\/910000000000/);
    await expect(whatsapp).toHaveAttribute("rel", "noopener noreferrer");
  });

  test("destination and package pages are navigable", async ({ page }) => {
    // The first hit compiles a dynamic route in `next dev`; allow for that.
    test.setTimeout(60_000);
    await hideConsent(page);
    await page.goto("/destinations");

    await page.getByRole("link", { name: "Placeholder Beach" }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Placeholder Beach", {
      timeout: 20_000,
    });

    await page.getByRole("link", { name: /Placeholder Beach 4-night/ }).click();
    await expect(page.getByRole("heading", { level: 1 })).toContainText(
      "Placeholder Beach 4-night",
      { timeout: 20_000 },
    );
    await expect(page.getByText("Price on request")).toBeVisible({ timeout: 20_000 });
  });

  test("consent banner records a choice and does not reappear", async ({ page }) => {
    await page.goto("/");
    const banner = page.getByRole("region", { name: "Cookie and analytics consent" });
    await expect(banner).toBeVisible();

    await page.getByRole("button", { name: "Reject analytics" }).click();
    await expect(banner).toBeHidden();

    await page.reload();
    await expect(page.getByRole("region", { name: "Cookie and analytics consent" })).toBeHidden();
  });

  test("privacy notice is reachable and labelled", async ({ page }) => {
    await hideConsent(page);
    await page.goto("/privacy");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Placeholder privacy notice");
  });
});
