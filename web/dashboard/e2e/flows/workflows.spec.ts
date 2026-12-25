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

test("a shadow run copies an inquiry, records feedback, generates a report and is signed no-go by the owner", async ({
  page,
  browser,
}) => {
  await signIn(page, "agent");
  await page.goto("/shadow");

  await expect(page.getByText("No inquiries have been copied into the shadow run yet.")).toBeVisible();
  await expect(page.getByText("Not ready")).toBeVisible();
  await expect(page.getByText("Only the owner can sign the go/no-go decision.")).toBeVisible();

  await page.getByLabel("External ID").fill("synthetic-shadow-flow-1");
  await page.getByLabel("Occurred at (UTC)").fill("2026-11-20T09:00");
  await page.getByLabel("Message body").fill("Synthetic shadow inquiry");
  await page.getByRole("button", { name: "Copy inquiry" }).click();

  await expect(page.getByText("Inquiry copied into the shadow run.")).toBeVisible();
  await expect(page.getByText("email · synthetic-shadow-flow-1")).toBeVisible();

  await page.getByText("Record feedback").click();
  await page.getByLabel("Staff minutes").fill("10");
  await page.getByLabel("Actual action").fill("Synthetic staff action");
  await page.getByRole("button", { name: "Save feedback" }).click();

  await expect(page.getByText("Staff feedback saved.")).toBeVisible();
  await expect(page.getByText("Feedback recorded")).toBeVisible();
  await expect(page.getByText("Synthetic staff action").first()).toBeVisible();

  await page.getByRole("button", { name: "Generate weekly report" }).click();

  await expect(page.getByText("Weekly report generated.")).toBeVisible();
  await expect(page.getByText("Week of 2026-11-16 to 2026-11-23")).toBeVisible();
  await page.getByText("Report content").click();
  await expect(page.getByText("Outbound audit events: 0")).toBeVisible();

  const reports = await page.request.get(`${MOCK}/shadow/reports`, {
    headers: { Authorization: "Bearer agent-token" },
  });
  expect(reports.ok()).toBeTruthy();
  const reportRows = (await reports.json()) as { summary: { outbound_event_count: number } }[];
  expect(reportRows[0].summary.outbound_event_count).toBe(0);

  const ownerContext = await browser.newContext();
  try {
    const owner = await ownerContext.newPage();
    await signIn(owner, "owner");
    await owner.goto("/shadow");

    await expect(owner.getByRole("button", { name: "Sign go" })).toBeDisabled();
    await expect(owner.getByText(/0 outbound audit event/).first()).toBeVisible();
    await owner.getByLabel("Decision notes").fill("Synthetic owner no-go decision");
    await owner.getByRole("button", { name: "Sign no-go" }).click();

    await expect(owner.getByText("No-go decision signed.")).toBeVisible();
    await expect(owner.getByRole("heading", { name: "no_go", level: 4 })).toBeVisible();
    await expect(owner.getByText("Synthetic owner no-go decision")).toBeVisible();
  } finally {
    await ownerContext.close();
  }
});

test("an agent monitors pilot readiness and the owner signs evidence and stage 1", async ({
  page,
  browser,
}) => {
  await signIn(page, "agent");
  await page.goto("/pilot");

  await expect(page.getByRole("heading", { name: "Live pilot readiness & monitoring" })).toBeVisible();
  await expect(page.getByText("Not ready")).toBeVisible();
  await expect(page.getByText("Only the owner can sign go-live evidence or record channel stages.")).toBeVisible();
  await expect(page.getByText("Owner review required; no automatic incident verdict.").first()).toBeVisible();

  const evidenceLabels = [
    "Accountant signed tax tables and invoice templates",
    "Lawyer reviewed consent/DPDP/marketing setup",
    "Backups restore-tested",
    "Kill switches rehearsed",
    "On-call plan",
    "No-training LLM agreement in place",
    "All LOCKED actions verified in staging",
    "Staff trained",
    "Customer-facing disclosures published",
    "Shadow run signed go by the owner",
    "Rollback rehearsed",
    "Narrow pilot scope approved by the owner",
    "Staged channel enablement recorded",
  ];

  const ownerContext = await browser.newContext();
  try {
    const owner = await ownerContext.newPage();
    await signIn(owner, "owner");
    await owner.goto("/pilot");

    await owner.getByLabel("Single pilot channel").selectOption("email");
    for (const label of ["Product scope reference", "Pilot staff roster reference", "Owner scope approval reference"]) {
      await owner.getByLabel(label).fill("synthetic-pilot-scope-ref");
    }
    for (const label of evidenceLabels) {
      await owner.getByLabel(label, { exact: true }).fill("synthetic-pilot-evidence-ref");
    }
    await owner.getByRole("button", { name: "Sign go-live checklist" }).click();

    await expect(owner.getByText("Go-live evidence signed.")).toBeVisible();
    await expect(owner.getByText("No owner go-live checklist has been signed yet.")).toHaveCount(0);
    await expect(owner.getByText("Not ready")).toBeVisible();

    await owner.getByLabel("Status").selectOption("enabled");
    await owner.getByLabel("Evidence reference").fill("synthetic-owner-enabled-email");
    await owner.getByRole("button", { name: "Record stage" }).click();

    await expect(owner.getByText("Channel stage recorded.")).toBeVisible();
    await expect(owner.getByText("Ready", { exact: true }).first()).toBeVisible();
    await expect(owner.getByText("Stage 1: email")).toBeVisible();
    await expect(owner.getByText(/Active channel flags: email/)).toBeVisible();
  } finally {
    await ownerContext.close();
  }

  const monitoring = await page.request.get(`${MOCK}/pilot/monitoring`, {
    headers: { Authorization: "Bearer agent-token" },
  });
  expect(monitoring.ok()).toBeTruthy();
  const body = (await monitoring.json()) as {
    incident_free: null;
    outbound_audit_events: Record<string, number>;
    auto_approved_locked_actions: number;
  };
  expect(body.incident_free).toBeNull();
  expect(Object.values(body.outbound_audit_events).reduce((a, b) => a + b, 0)).toBe(0);
  expect(body.auto_approved_locked_actions).toBe(0);
});

test("operations screen shows only the records each role may read", async ({ page, browser }) => {
  await signIn(page, "agent");
  await page.goto("/operations");
  await expect(page.getByRole("heading", { name: "Bookings & invoices" })).toBeVisible();
  await expect(page.getByText("MockAir")).toBeVisible();
  await expect(page.getByText("Your role cannot view invoices.")).toBeVisible();

  const accountantContext = await browser.newContext();
  try {
    const accountant = await accountantContext.newPage();
    await accountant.goto("/login");
    await accountant.getByLabel("Email").fill("accountant@example.test");
    await accountant.getByLabel("Password").fill("SyntheticPass123!");
    await accountant.getByRole("button", { name: "Sign in" }).click();
    await expect(accountant.getByRole("link", { name: "Approvals" })).toBeVisible();
    await accountant.goto("/operations");
    await expect(accountant.getByText("Your role cannot view bookings.")).toBeVisible();
    await expect(accountant.getByText("INV/2026-27/1")).toBeVisible();
  } finally {
    await accountantContext.close();
  }
});

test("populated screens have no serious axe violations", async ({ page }) => {
  await signIn(page, "agent");
  for (const route of [
    "/approvals",
    `/approvals/${APPROVE_ID}`,
    "/inbox",
    "/shadow",
    "/pilot",
    "/operations",
  ]) {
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
