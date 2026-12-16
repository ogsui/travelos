import { expect, test } from "@playwright/test";

const CONSENT_KEY = "travelos.site.consent.v1";

test.describe("inquiry form", () => {
  test("submits captured attribution without any analytics request", async ({ page }) => {
    await page.addInitScript((key: string) => {
      window.localStorage.setItem(key, "denied");
    }, CONSENT_KEY);

    let posted: Record<string, unknown> | null = null;
    await page.route("**/channels/web-form", async (route) => {
      posted = route.request().postDataJSON() as Record<string, unknown>;
      await route.fulfill({
        status: 202,
        contentType: "application/json",
        body: JSON.stringify({ accepted: true, duplicate: false }),
      });
    });

    const hosts = new Set<string>();
    page.on("request", (request) => hosts.add(new URL(request.url()).hostname));

    await page.goto(
      "/inquiry?utm_source=newsletter&utm_medium=email&utm_campaign=diwali&referral_code=FRIEND-20",
    );
    await page.getByLabel("Name").fill("Taylor Example");
    await page.getByLabel("Email").fill("taylor@example.test");
    await page.getByLabel("Message").fill("Please help plan a synthetic trip.");
    await page.getByRole("button", { name: "Send enquiry" }).click();

    await expect(page.getByText("Enquiry received")).toBeVisible();
    expect(posted).toMatchObject({
      name: "Taylor Example",
      email: "taylor@example.test",
      utm_source: "newsletter",
      utm_medium: "email",
      utm_campaign: "diwali",
      referral_code: "FRIEND-20",
    });
    expect([...hosts].filter((host) => !["127.0.0.1", "api.test"].includes(host))).toEqual([]);
  });
});
