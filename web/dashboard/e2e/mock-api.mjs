/** Deterministic in-memory API stub for the committed browser workflow tests.
 *
 * This is a test double, not a second implementation of TravelOS policy. It
 * returns the same shapes the real API returns and holds state only for the
 * lifetime of one Playwright run. It never sends a message, moves money or
 * touches real data. The real decision/timer rules stay covered by the Python
 * integration suite.
 */

import { createServer } from "node:http";

const PORT = Number(process.env.MOCK_API_PORT ?? 3200);
const NOW = "2026-12-05T09:00:00.000Z";
const MONEY = (paise) => ({ paise, currency: "INR" });

const USERS = {
  "agent-token": {
    id: "01960000-0000-7000-8000-0000000000a1",
    email: "agent@example.test",
    role: "agent",
    is_active: true,
    mfa_enrolled: false,
  },
  "owner-token": {
    id: "01960000-0000-7000-8000-0000000000a2",
    email: "owner@example.test",
    role: "owner",
    is_active: true,
    mfa_enrolled: true,
  },
};

const approvals = [
  {
    id: "01960000-0000-7000-8000-000000000001",
    action_type: "quote.send",
    subject_type: "quote",
    subject_id: "01960000-0000-7000-8000-0000000000b1",
    requested_by: null,
    status: "pending",
    level: "A1",
    proposed: {
      revision_number: 1,
      total_paise: 108400,
      currency: "INR",
      channel: "email",
      purpose: "transactional",
    },
    final: null,
    reason: null,
    requires_four_eyes: false,
    approvals_needed: 1,
    approvals_count: 0,
    reviewer_id: null,
    second_reviewer_id: null,
    expires_at: null,
    escalated_at: null,
    decided_at: null,
    created_at: NOW,
  },
  {
    id: "01960000-0000-7000-8000-000000000002",
    action_type: "support.disruption",
    subject_type: "inquiry",
    subject_id: "01960000-0000-7000-8000-0000000000b2",
    requested_by: null,
    status: "pending",
    level: "A1",
    proposed: { inquiry_id: "01960000-0000-7000-8000-0000000000b2" },
    final: null,
    reason: null,
    requires_four_eyes: false,
    approvals_needed: 1,
    approvals_count: 0,
    reviewer_id: null,
    second_reviewer_id: null,
    expires_at: null,
    escalated_at: null,
    decided_at: null,
    created_at: NOW,
  },
];

const tasks = [
  {
    id: "01960000-0000-7000-8000-0000000000c1",
    task_type: "conversation.handoff",
    subject_type: "inquiry",
    subject_id: "01960000-0000-7000-8000-0000000000b2",
    title: "Handoff: price question",
    assignee_role: "agent",
    assignee_user_id: null,
    due_at: null,
    priority: "normal",
    status: "open",
    created_at: NOW,
  },
];

const drafts = [
  {
    id: "01960000-0000-7000-8000-0000000000d1",
    inquiry_id: "01960000-0000-7000-8000-0000000000b2",
    conversation_id: "01960000-0000-7000-8000-0000000000e1",
    contact_id: null,
    approval_id: null,
    channel: "whatsapp",
    kind: "clarification",
    body: "Could you share your travel dates?",
    question_codes: ["start_date"],
    status: "draft",
    created_at: NOW,
    sent_at: null,
    editable: true,
  },
];

const messages = [
  {
    id: "01960000-0000-7000-8000-0000000000f1",
    conversation_id: "01960000-0000-7000-8000-0000000000e1",
    customer_id: null,
    contact_id: null,
    channel: "whatsapp",
    direction: "inbound",
    body: "We want a trip to Goa in February.",
    media_refs: [],
    template_id: null,
    status: "received",
    occurred_at: NOW,
  },
];

const flags = [
  { key: "email", enabled: false, source: "default", scope: "global" },
  { key: "whatsapp", enabled: false, source: "operator_kill_switch", scope: "global" },
  { key: "portal_automation", enabled: false, source: "default", scope: "global" },
];

const snapshot = structuredClone({ approvals, tasks, drafts, messages });

function resetState() {
  for (const [key, rows] of Object.entries(snapshot)) {
    const target = { approvals, tasks, drafts, messages }[key];
    target.length = 0;
    target.push(...structuredClone(rows));
  }
}

function json(res, status, payload) {
  res.writeHead(status, { "content-type": "application/json" });
  res.end(JSON.stringify(payload));
}

async function readBody(req) {
  let text = "";
  for await (const chunk of req) {
    text += chunk;
  }
  if (!text) {
    return {};
  }
  try {
    return JSON.parse(text);
  } catch {
    return {};
  }
}

function currentUser(req) {
  const token = String(req.headers.authorization ?? "").replace(/^Bearer\s+/, "");
  return USERS[token] ?? null;
}

function subjectFor(id) {
  return {
    approval_id: id,
    action_type: "quote.send",
    subject_type: "quote",
    subject_id: approvals[0].subject_id,
    kind: "quote",
    unsupported_reason: null,
    context_visible: true,
    quote: {
      state: "PENDING_APPROVAL",
      expires_at: "2027-01-01T00:00:00.000Z",
      requested_revision: 1,
      revision: {
        number: 1,
        total: MONEY(108400),
        lines: [
          { kind: "supplier", description: "Supplier cost", amount: MONEY(100000) },
          { kind: "margin", description: "Agency margin", amount: MONEY(8400) },
        ],
      },
      requested_total: MONEY(108400),
      requested_total_matches: true,
      pricing: {
        status: "ok",
        floor: MONEY(103000),
        target: MONEY(104000),
        ceiling: MONEY(110000),
        recommended: MONEY(105000),
        customer_price: MONEY(108400),
        lines: [{ kind: "margin", label: "Agency margin", amount: MONEY(8400) }],
        explanation: [],
        warnings: [],
        gaps: [],
        rule_version: 1,
        tax_table_version: 1,
      },
      diff: null,
      itinerary: {
        trip_kind: "package",
        option_tier: "standard",
        start_date: "2027-02-10",
        end_date: "2027-02-13",
        items: [
          {
            component_type: "flight",
            supplier: "MockAir",
            quantity: 2,
            unit_basis: "traveller",
            cost: MONEY(100000),
            fare_rules: { cancellation: { refundable: true } },
          },
        ],
      },
      channel: "email",
      purpose: "transactional",
    },
    requirement: {
      version: 2,
      data: { destinations: ["Goa"] },
      field_confidence: { destinations: 0.91 },
      missing_fields: [],
      created_at: NOW,
    },
    messages: [{ channel: "whatsapp", body: "We want a trip to Goa in February.", occurred_at: NOW }],
  };
}

async function route(req, res) {
  const url = new URL(req.url ?? "/", `http://127.0.0.1:${PORT}`);
  const path = url.pathname;
  const method = req.method ?? "GET";

  if (path === "/health") {
    return json(res, 200, { status: "ok" });
  }
  if (path === "/mock/reset" && method === "POST") {
    resetState();
    return json(res, 200, { ok: true });
  }
  // Mock-only fixture: emulate the state an elapsed escalation timer writes.
  const escalate = path.match(/^\/mock\/escalate\/([^/]+)$/);
  if (escalate && method === "POST") {
    const row = approvals.find((item) => item.id === escalate[1]);
    if (!row) {
      return json(res, 404, { error: "approval_not_found" });
    }
    row.status = "escalated";
    row.escalated_at = NOW;
    tasks.push({
      id: "01960000-0000-7000-8000-0000000000c2",
      task_type: "approval.escalated",
      subject_type: "approval",
      subject_id: row.id,
      title: "Escalated approval needs review",
      assignee_role: "owner",
      assignee_user_id: null,
      due_at: null,
      priority: "high",
      status: "open",
      created_at: NOW,
    });
    return json(res, 200, { ok: true });
  }

  if (path === "/auth/login" && method === "POST") {
    const body = await readBody(req);
    if (!body.password) {
      return json(res, 422, { error: "invalid_credentials" });
    }
    const role = String(body.email).startsWith("owner") ? "owner" : "agent";
    if (role === "owner" && !body.totp_code) {
      return json(res, 422, { error: "mfa_required" });
    }
    if (role === "owner" && body.totp_code !== "123456") {
      return json(res, 422, { error: "invalid_mfa_code" });
    }
    return json(res, 200, {
      user: USERS[`${role}-token`],
      access_token: `${role}-token`,
      expires_at: new Date(Date.now() + 3_600_000).toISOString(),
      csrf_token: "mock-csrf",
    });
  }

  const user = currentUser(req);
  if (!user) {
    return json(res, 401, { error: "unauthenticated" });
  }

  if (path === "/auth/logout" && method === "POST") {
    return json(res, 200, null);
  }
  if (path === "/auth/me" && method === "GET") {
    return json(res, 200, user);
  }

  if (path === "/approvals" && method === "GET") {
    const wanted = url.searchParams.get("status");
    return json(
      res,
      200,
      approvals.filter((item) => !wanted || item.status === wanted),
    );
  }

  const decision = path.match(/^\/approvals\/([^/]+)\/decision$/);
  if (decision && method === "POST") {
    const row = approvals.find((item) => item.id === decision[1]);
    if (!row) {
      return json(res, 404, { error: "approval_not_found" });
    }
    const body = await readBody(req);
    if (!["approve", "reject", "edit"].includes(body.decision)) {
      return json(res, 422, { error: "invalid_decision" });
    }
    if (body.decision === "reject" && !body.reason) {
      return json(res, 422, { error: "reason_required" });
    }
    row.status = body.decision === "approve" ? "approved" : "rejected";
    row.decided_at = NOW;
    row.reason = body.reason ?? null;
    return json(res, 200, row);
  }

  const detail = path.match(/^\/approvals\/([^/]+)$/);
  if (detail && method === "GET") {
    const row = approvals.find((item) => item.id === detail[1]);
    return row ? json(res, 200, row) : json(res, 404, { error: "approval_not_found" });
  }
  const subjectMatch = path.match(/^\/approvals\/([^/]+)\/subject$/);
  if (subjectMatch && method === "GET") {
    return json(res, 200, subjectFor(subjectMatch[1]));
  }

  if (path === "/human-tasks" && method === "GET") {
    return json(res, 200, tasks.filter((item) => item.status === "open"));
  }

  if (path === "/crm/timeline" && method === "GET") {
    const conversationId = url.searchParams.get("conversation_id");
    return json(
      res,
      200,
      conversationId ? messages.filter((item) => item.conversation_id === conversationId) : messages,
    );
  }

  if (path === "/drafts" && method === "GET") {
    return json(res, 200, drafts);
  }
  const draftMatch = path.match(/^\/drafts\/([^/]+)$/);
  if (draftMatch && method === "PATCH") {
    const row = drafts.find((item) => item.id === draftMatch[1]);
    if (!row) {
      return json(res, 404, { error: "draft_not_found" });
    }
    const body = await readBody(req);
    if (!row.editable) {
      return json(res, 409, { error: "draft_not_editable" });
    }
    if (typeof body.body !== "string" || !body.body.trim()) {
      return json(res, 422, { error: "invalid_draft_body" });
    }
    if (body.body.trim() === row.body) {
      return json(res, 422, { error: "draft_unchanged" });
    }
    row.body = body.body.trim();
    return json(res, 200, row);
  }

  if (path === "/admin/flags" && method === "GET") {
    return json(res, 200, flags);
  }
  const flagMatch = path.match(/^\/admin\/flags\/([^/]+)$/);
  if (flagMatch && method === "PUT") {
    const row = flags.find((item) => item.key === flagMatch[1]);
    if (!row) {
      return json(res, 404, { error: "unknown_kill_switch" });
    }
    if (row.source === "operator_kill_switch") {
      return json(res, 409, { error: "operator_switch_held" });
    }
    const body = await readBody(req);
    row.enabled = Boolean(body.enabled);
    row.source = "database";
    return json(res, 200, row);
  }

  return json(res, 404, { error: "not_found" });
}

createServer((req, res) => {
  route(req, res).catch(() => json(res, 500, { error: "mock_error" }));
}).listen(PORT, "127.0.0.1", () => {
  console.log(`[mock-api] ready on http://127.0.0.1:${PORT}`);
});
