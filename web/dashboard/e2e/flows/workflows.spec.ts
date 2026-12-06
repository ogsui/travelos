import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

const MOCK = "http://127.0.0.1:3200";
const APPROVE_ID = "01960000-0000-7000-8000-000000000001";
const ESCALATE_ID = "01960000-0000-7000-8000-000000000002";
const AXE = path.join(process.cwd(), "node_modules", "axe-core", "axe.min.js");

type AxeViolation = {
  id: string;
  impact: string | null;
  help: string;
  nodes: { html: string }[];
};

test.beforeEach(async ({ request }) => {
  const response = await request.post(`${MOCK}/mock/reset`);
  expect(response.ok()).toBeTruthy();
});

async function signIn(page: Page, role: "agent" | "owner"): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("Email").fill(`${role}@example.test`);
  await page.getByLabel("Password").fill("SyntheticPass123!");
  await page.getByRole("button", { name: "Sign in" }).click();
  if (role === "owner") {
    await page.getByLabel("Authentication code").fill("123456");
    await page.getByRole("button", { name: "Verify code" }).click();
  }
  await expect(page.getByRole("link", { name: "Approvals" })).toBeVisible();
}

async function openApproval(page: Page, id: string): Promise<void> {
  await page.goto("/approvals");
  await page.getByRole("link", { name: `Review approval ${id}` }).click();
  await expect(page.getByRole("heading", { name: "quote.send", level: 1 })).toBeVisible();
}

test("an agent approves a pending quote send", async ({ page }) => {
  await signIn(page, "agent");
  await openApproval(page, APPROVE_ID);

  await page.getByRole("button", { name: "Approve" }).click();

  await expect(page).toHaveURL(/decided=approve/);
  await expect(page.getByText("Approval recorded.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Approvals waiting" })).toBeVisible();
});

test("a rejection needs a reason and is recorded", async ({ page }) => {
  await signIn(page, "agent");
  await openApproval(page, APPROVE_ID);

  await page.getByRole("button", { name: "Reject" }).click();
  await expect(page.getByText("A reason is required to reject.")).toBeVisible();

  await page.getByLabel("Reason").fill("Synthetic rejection reason");
  await page.getByRole("button", { name: "Reject" }).click();

  await expect(page).toHaveURL(/decided=reject/);
  await expect(page.getByText("Rejection recorded.")).toBeVisible();
});

test("a draft is edited in the inbox without sending", async ({ page }) => {
  await signIn(page, "agent");
  await page.goto("/inbox");
  await page.getByRole("navigation", { name: "Conversations" }).getByRole("link").click();
  await expect(page.getByText("We want a trip to Goa in February.")).toBeVisible();

  const editor = page.getByLabel("Edit message");
  await editor.fill("Could you share your travel dates and preferred budget?");
  await page.getByRole("button", { name: "Save draft" }).click();

  await expect(page.getByText("Draft saved.")).toBeVisible();
  await page.goto("/inbox");
  await expect(page.getByLabel("Edit message")).toHaveValue(
    "Could you share your travel dates and preferred budget?",
  );
});

test("an escalated approval appears in the owner's task queue", async ({ page, browser }) => {
  await signIn(page, "agent");
  // The mock-only route writes the state an elapsed escalation timer writes.
  // Timer logic itself is covered by the Python integration suite.
  const fired = await page.request.post(`${MOCK}/mock/escalate/${ESCALATE_ID}`);
  expect(fired.ok()).toBeTruthy();

  const ownerContext = await browser.newContext();
  try {
    const owner = await ownerContext.newPage();
    await signIn(owner, "owner");
    await owner.goto("/approvals");
    await expect(owner.getByText("Escalated approval needs review")).toBeVisible();
  } finally {
    await ownerContext.close();
  }
});

test("populated screens have no serious axe violations", async ({ page }) => {
  await signIn(page, "agent");
  for (const route of ["/approvals", `/approvals/${APPROVE_ID}`, "/inbox"]) {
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
    expect(
      blocking.map(
        (item) => `${item.id}: ${item.help} :: ${item.nodes.map((node) => node.html).join(" | ")}`,
      ),
      `${route} accessibility`,
    ).toEqual([]);
  }
});
