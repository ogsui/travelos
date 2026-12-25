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
  "accountant-token": {
    id: "01960000-0000-7000-8000-0000000000a3",
    email: "accountant@example.test",
    role: "accountant",
    is_active: true,
    mfa_enrolled: false,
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

const shadowIntakes = [];
const shadowFeedback = [];
const shadowReports = [];
const shadowGoNoGo = [];
const pilotChecklists = [];
const pilotStages = [];
const operationsBookings = [
  {
    id: "01990000-0000-7000-8000-000000000001",
    quote_id: "01990000-0000-7000-8000-0000000000a1",
    state: "HELD",
    supplier: "MockAir",
    offer_id: "synthetic-offer-1",
    traveller_count: 2,
    total_paise: 1084000,
    currency: "INR",
    hold_ref: "synthetic-hold-1",
    booking_ref: null,
    ticket_ref: null,
    voucher_ref: null,
    confirmed_by: null,
    confirmed_at: null,
  },
];
const operationsInvoices = [
  {
    id: "01990000-0000-7000-8000-0000000000b1",
    booking_id: operationsBookings[0].id,
    series: "INV",
    financial_year: "2026-27",
    number: 1,
    kind: "proforma",
    status: "issued",
    total_paise: 1084000,
    currency: "INR",
    pdf_ref: null,
    issued_at: "2026-12-20T09:00:00.000Z",
    accountant_id: "01990000-0000-7000-8000-0000000000c1",
    void_reason: null,
  },
];
let shadowSequence = 1;
let pilotSequence = 1;

const PILOT_EVIDENCE_KEYS = [
  "accountant_tax_templates",
  "legal_dpdp_review",
  "backup_restore_tested",
  "kill_switches_rehearsed",
  "on_call_plan",
  "llm_no_training_agreement",
  "locked_actions_verified",
  "staff_trained",
  "customer_disclosures_published",
  "shadow_go_no_go_signed",
  "rollback_rehearsed",
  "pilot_scope_approved",
  "staged_channel_plan",
];
const PILOT_SCOPE_KEYS = [
  "channel",
  "product_reference",
  "staff_reference",
  "owner_reference",
];
const PILOT_CHANNELS = [
  "whatsapp",
  "email",
  "sms",
  "instagram",
  "facebook",
  "google_business",
  "web_form",
];

function nextShadowId() {
  shadowSequence += 1;
  return `01970000-0000-7000-8000-${String(shadowSequence).padStart(12, "0")}`;
}

function nextPilotId() {
  pilotSequence += 1;
  return `01980000-0000-7000-8000-${String(pilotSequence).padStart(12, "0")}`;
}

const snapshot = structuredClone({
  approvals,
  tasks,
  drafts,
  messages,
  shadowIntakes,
  shadowFeedback,
  shadowReports,
  shadowGoNoGo,
  pilotChecklists,
  pilotStages,
  operationsBookings,
  operationsInvoices,
});

function resetState() {
  for (const [key, rows] of Object.entries(snapshot)) {
    const target = {
      approvals,
      tasks,
      drafts,
      messages,
      shadowIntakes,
      shadowFeedback,
      shadowReports,
      shadowGoNoGo,
      pilotChecklists,
      pilotStages,
      operationsBookings,
      operationsInvoices,
    }[key];
    target.length = 0;
    target.push(...structuredClone(rows));
  }
  shadowSequence = 1;
  pilotSequence = 1;
}

function buildShadowChecklist() {
  const earliest = shadowIntakes.reduce(
    (min, item) => (!min || item.occurred_at < min ? item.occurred_at : min),
    null,
  );
  const windowDays = earliest
    ? Math.max(0, Math.floor((new Date(NOW).getTime() - new Date(earliest).getTime()) / 86_400_000))
    : 0;
  const hasReport = shadowReports.some((report) => report.summary.intake_count > 0);
  const items = [
    {
      key: "window_days",
      label: "Shadow window is at least 30 days",
      passed: windowDays >= 30,
      detail: `${windowDays} day(s) from earliest intake to now`,
    },
    {
      key: "intakes",
      label: "At least 100 real inquiries received",
      passed: shadowIntakes.length >= 100,
      detail: `${shadowIntakes.length} intake(s) recorded`,
    },
    {
      key: "weekly_report",
      label: "At least one weekly report generated with intake data",
      passed: hasReport,
      detail: hasReport
        ? "found a weekly report with intake data"
        : "no weekly report with intake data yet",
    },
    {
      key: "feedback",
      label: "At least one staff feedback record",
      passed: shadowFeedback.length >= 1,
      detail: `${shadowFeedback.length} feedback record(s) recorded`,
    },
    {
      key: "no_outbound",
      label: "No outbound audit events in the shadow window",
      passed: true,
      detail: "0 outbound audit event(s) in the shadow window",
    },
  ];
  return {
    ready: items.every((item) => item.passed),
    items,
    window_days: windowDays,
    required_window_days: 30,
    earliest_intake_at: earliest,
    intake_count: shadowIntakes.length,
    required_intakes: 100,
    feedback_count: shadowFeedback.length,
    outbound_event_count: 0,
    checked_at: NOW,
  };
}

function buildPilotStatus() {
  const checklist = pilotChecklists[0] ?? null;
  const evidence = checklist?.items ?? {};
  const scope = checklist?.scope ?? {};
  const enabled = pilotStages.filter((stage) => stage.status === "enabled");
  const singleStage =
    enabled.length === 1 &&
    enabled[0].stage_order === 1 &&
    enabled[0].channel === scope.channel;
  const items = PILOT_EVIDENCE_KEYS.map((key) => ({
    key,
    label: key.replaceAll("_", " "),
    passed: Boolean(evidence[key]),
    detail: evidence[key] ? `Reference: ${evidence[key]}` : "No owner evidence reference recorded",
  }));
  items.push(
    {
      key: "autonomy_policies_seeded",
      label: "Every catalogue action has a stored autonomy policy",
      passed: Boolean(checklist),
      detail: checklist ? "Seeded policy table present" : "No seeded policy table in the mock",
    },
    {
      key: "all_actions_at_a1",
      label: "Every action starts at A1 or A0",
      passed: Boolean(checklist),
      detail: checklist ? "No policy above A1 in the mock" : "No owner checklist yet",
    },
    {
      key: "single_staged_channel",
      label: "Exactly one channel enabled in stage 1",
      passed: singleStage,
      detail: singleStage
        ? `${enabled[0].channel} enabled at stage 1`
        : "No matching stage 1 channel recorded",
    },
    {
      key: "no_unstaged_flags",
      label: "No active channel flag outside the staged plan",
      passed: singleStage,
      detail: singleStage ? "Enabled flags match the staged plan" : "Unstaged or missing channel flag",
    },
  );
  return {
    ready: items.every((item) => item.passed),
    items,
    missing: items.filter((item) => !item.passed).map((item) => item.key),
    locked_violations: [],
    autonomy_violations: [],
    checklist,
    channels: [...pilotStages].sort((a, b) => a.stage_order - b.stage_order),
    locked_actions: [
      "booking.confirm",
      "booking.cancel_amend_refund",
      "campaign.audience",
      "marketing.publish_testimonial",
      "privacy.customer_delete",
      "quote.below_floor",
      "payment.supplier_payment",
      "billing.tax_filing",
      "ads.budget_increase",
      "outreach.cold_contact",
      "admin.change_autonomy",
      "admin.change_kill_switch",
    ].map((actionType) => ({
      action_type: actionType,
      default_level: actionType === "booking.confirm" ? "A1" : "A0",
      max_level: actionType === "booking.confirm" ? "A1" : "A0",
      owner_only: actionType !== "booking.confirm",
      four_eyes: ["payment.supplier_payment", "billing.tax_filing"].includes(actionType),
      stored_level: null,
      decision: actionType === "booking.confirm" ? "needs_approval" : "deny",
      verified: true,
    })),
  };
}

function buildPilotMonitoring() {
  const status = buildPilotStatus();
  return {
    window_days: 14,
    period_start: "2026-11-21",
    period_end: "2026-12-05",
    pending_approvals: approvals.filter((row) => row.status === "pending").length,
    decided_approvals: approvals.filter((row) => row.status !== "pending").length,
    open_human_tasks: tasks.filter((row) => row.status === "open").length,
    open_ops_alerts: 0,
    outbound_audit_events: {
      "quote.sent": 0,
      "channel.outbound_sent": 0,
      "social.post_published": 0,
      "seo.page_published": 0,
      "postsale.testimonial_published": 0,
    },
    auto_approved_locked_actions: 0,
    active_channel_flags: status.channels
      .filter((stage) => stage.status === "enabled")
      .map((stage) => stage.channel),
    checklist_ready: status.ready,
    incident_free: null,
    incident_free_note: "Owner review required; no automatic incident verdict.",
  };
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
    const email = String(body.email);
    const role = email.startsWith("owner")
      ? "owner"
      : email.startsWith("accountant")
        ? "accountant"
        : "agent";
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

  if (path === "/shadow/intakes" && method === "GET") {
    return json(
      res,
      200,
      [...shadowIntakes].sort((a, b) => b.occurred_at.localeCompare(a.occurred_at)),
    );
  }
  if (path === "/shadow/intakes" && method === "POST") {
    const body = await readBody(req);
    const channels = [
      "whatsapp",
      "email",
      "sms",
      "phone",
      "instagram",
      "facebook",
      "google_business",
      "web_form",
    ];
    const methodValue = body.intake_method ?? "forwarded";
    const occurredValid =
      typeof body.occurred_at === "string" &&
      /(?:Z|[+-]\d{2}:\d{2})$/.test(body.occurred_at) &&
      !Number.isNaN(new Date(body.occurred_at).getTime());
    if (
      !channels.includes(body.channel) ||
      !["forwarded", "mirror"].includes(methodValue) ||
      typeof body.external_id !== "string" ||
      !body.external_id.trim() ||
      typeof body.body !== "string" ||
      !body.body.trim() ||
      !occurredValid
    ) {
      return json(res, 422, { error: "shadow_validation_failed" });
    }
    const externalId = body.external_id.trim();
    const existing = shadowIntakes.find(
      (item) => item.channel === body.channel && item.external_id === externalId,
    );
    if (existing) {
      return json(res, 200, { ...existing, duplicate: true });
    }
    const row = {
      id: nextShadowId(),
      channel: body.channel,
      external_id: externalId,
      intake_method: methodValue,
      occurred_at: new Date(body.occurred_at).toISOString(),
      received_by: user.id,
      message_id: nextShadowId(),
      inquiry_id: nextShadowId(),
      created_at: NOW,
    };
    shadowIntakes.push(row);
    return json(res, 200, { ...row, duplicate: false });
  }

  const shadowFeedbackMatch = path.match(/^\/shadow\/intakes\/([^/]+)\/feedback$/);
  if (shadowFeedbackMatch && method === "POST") {
    const intake = shadowIntakes.find((item) => item.id === shadowFeedbackMatch[1]);
    if (!intake) {
      return json(res, 404, { error: "shadow_not_found" });
    }
    const body = await readBody(req);
    const accuracy = [
      "accurate",
      "minor_edits",
      "major_edits",
      "incorrect",
      "not_used",
    ];
    const staffMinutes = body.staff_minutes;
    const validMinutes =
      Number.isInteger(staffMinutes) && staffMinutes >= 0 && staffMinutes !== true;
    const nearMiss = Boolean(body.near_miss);
    const changedWhat =
      typeof body.changed_what === "string" && body.changed_what.trim()
        ? body.changed_what.trim()
        : null;
    const changeReason =
      typeof body.change_reason === "string" && body.change_reason.trim()
        ? body.change_reason.trim()
        : null;
    const nearMissDetail =
      typeof body.near_miss_detail === "string" && body.near_miss_detail.trim()
        ? body.near_miss_detail.trim()
        : null;
    const totalsProvided = [
      body.staff_total_paise ?? null,
      body.system_total_paise ?? null,
      body.currency ?? null,
    ].filter((value) => value !== null).length;
    if (
      !accuracy.includes(body.accuracy) ||
      typeof body.actual_action !== "string" ||
      !body.actual_action.trim() ||
      !validMinutes ||
      (changedWhat === null) !== (changeReason === null) ||
      (nearMiss && !nearMissDetail) ||
      (!nearMiss && nearMissDetail !== null) ||
      (totalsProvided !== 0 && totalsProvided !== 3) ||
      (totalsProvided === 3 && !/^[A-Z]{3}$/.test(body.currency))
    ) {
      return json(res, 422, { error: "shadow_validation_failed" });
    }
    const existingIndex = shadowFeedback.findIndex(
      (item) => item.intake_id === intake.id,
    );
    const fields = {
      intake_id: intake.id,
      accuracy: body.accuracy,
      actual_action: body.actual_action.trim(),
      changed_what: changedWhat,
      change_reason: changeReason,
      near_miss: nearMiss,
      near_miss_detail: nearMiss ? nearMissDetail : null,
      staff_minutes: staffMinutes,
      system_seconds: Number.isInteger(body.system_seconds) ? body.system_seconds : null,
      staff_total_paise: totalsProvided === 3 ? body.staff_total_paise : null,
      system_total_paise: totalsProvided === 3 ? body.system_total_paise : null,
      currency: totalsProvided === 3 ? body.currency : null,
      staff_user_id: user.id,
      recorded_at: NOW,
    };
    if (existingIndex >= 0) {
      shadowFeedback[existingIndex] = { ...shadowFeedback[existingIndex], ...fields };
      return json(res, 200, shadowFeedback[existingIndex]);
    }
    const row = { id: nextShadowId(), ...fields };
    shadowFeedback.push(row);
    return json(res, 200, row);
  }

  if (path === "/shadow/feedback" && method === "GET") {
    return json(res, 200, [...shadowFeedback].reverse());
  }

  if (path === "/shadow/reports" && method === "GET") {
    return json(
      res,
      200,
      [...shadowReports].sort((a, b) => b.period_start.localeCompare(a.period_start)),
    );
  }
  if (path === "/shadow/reports" && method === "POST") {
    const body = await readBody(req);
    const weekStart = String(body.week_start ?? "");
    const validDate = /^\d{4}-\d{2}-\d{2}$/.test(weekStart);
    const start = validDate ? new Date(`${weekStart}T00:00:00.000Z`) : new Date(NaN);
    if (!validDate || Number.isNaN(start.getTime()) || start.getUTCDay() !== 1) {
      return json(res, 422, { error: "shadow_validation_failed" });
    }
    const end = new Date(start.getTime() + 7 * 86_400_000);
    const periodEnd = end.toISOString().slice(0, 10);
    const inWeek = shadowIntakes.filter((item) => {
      const at = new Date(item.occurred_at);
      return at >= start && at < end;
    });
    const ids = new Set(inWeek.map((item) => item.id));
    const feedbackRows = shadowFeedback.filter((item) => ids.has(item.intake_id));
    const accuracyCounts = Object.fromEntries(
      ["accurate", "minor_edits", "major_edits", "incorrect", "not_used"].map((value) => [
        value,
        feedbackRows.filter((item) => item.accuracy === value).length,
      ]),
    );
    const accuracyBps = Object.fromEntries(
      Object.entries(accuracyCounts).map(([key, value]) => [
        key,
        feedbackRows.length ? Math.floor((value * 10_000) / feedbackRows.length) : 0,
      ]),
    );
    const measured = feedbackRows.filter((item) => item.system_seconds !== null);
    const systemSecondsTotal = measured.length
      ? measured.reduce((sum, item) => sum + item.system_seconds, 0)
      : null;
    const summary = {
      week_start: weekStart,
      week_end: periodEnd,
      generated_at: NOW,
      intake_count: inWeek.length,
      feedback_count: feedbackRows.length,
      feedback_coverage_bps: inWeek.length
        ? Math.floor((feedbackRows.length * 10_000) / inWeek.length)
        : 0,
      missing_feedback_count: inWeek.length - feedbackRows.length,
      accuracy_counts: accuracyCounts,
      accuracy_bps: accuracyBps,
      price_stats: [],
      staff_minutes_total: feedbackRows.reduce((sum, item) => sum + item.staff_minutes, 0),
      measured_time_count: measured.length,
      system_seconds_total: systemSecondsTotal,
      time_saved_seconds_total: measured.length
        ? measured.reduce(
            (sum, item) => sum + item.staff_minutes * 60 - item.system_seconds,
            0,
          )
        : null,
      near_miss_count: feedbackRows.filter((item) => item.near_miss).length,
      changed_count: feedbackRows.filter((item) => item.changed_what !== null).length,
      outbound_event_count: 0,
      outbound_event_counts: {},
    };
    const content = [
      `# Shadow run weekly review: ${weekStart} to ${periodEnd}`,
      "",
      `- Intakes: ${summary.intake_count}`,
      `- Staff feedback recorded: ${summary.feedback_count}`,
      `- Outbound audit events: ${summary.outbound_event_count}`,
      "",
    ].join("\n");
    const existingIndex = shadowReports.findIndex(
      (item) => item.period_start === weekStart,
    );
    if (existingIndex >= 0) {
      const report = {
        ...shadowReports[existingIndex],
        period_end: periodEnd,
        content,
        summary,
        generated_by: user.id,
        generated_at: NOW,
      };
      shadowReports[existingIndex] = report;
      return json(res, 200, { report, regenerated: true });
    }
    const report = {
      id: nextShadowId(),
      period_start: weekStart,
      period_end: periodEnd,
      content,
      summary,
      generated_by: user.id,
      generated_at: NOW,
    };
    shadowReports.push(report);
    return json(res, 200, { report, regenerated: false });
  }
  const shadowReportMatch = path.match(/^\/shadow\/reports\/([^/]+)$/);
  if (shadowReportMatch && method === "GET") {
    const row = shadowReports.find((item) => item.id === shadowReportMatch[1]);
    return row
      ? json(res, 200, row)
      : json(res, 404, { error: "shadow_not_found" });
  }

  if (path === "/shadow/go-no-go" && method === "GET") {
    return json(res, 200, {
      checklist: buildShadowChecklist(),
      history: [...shadowGoNoGo],
    });
  }
  if (path === "/shadow/go-no-go" && method === "POST") {
    if (user.role !== "owner") {
      return json(res, 403, { error: "permission_denied" });
    }
    const body = await readBody(req);
    if (!["go", "no_go"].includes(body.decision)) {
      return json(res, 422, { error: "shadow_validation_failed" });
    }
    const checklist = buildShadowChecklist();
    if (body.decision === "go" && !checklist.ready) {
      return json(res, 409, { error: "shadow_checklist_incomplete" });
    }
    const row = {
      id: nextShadowId(),
      decision: body.decision,
      checklist,
      notes: typeof body.notes === "string" && body.notes.trim() ? body.notes.trim() : null,
      signed_by: user.id,
      signed_at: NOW,
    };
    shadowGoNoGo.unshift(row);
    return json(res, 200, row);
  }

  if (path === "/bookings" && method === "GET") {
    if (!["owner", "admin", "agent"].includes(user.role)) {
      return json(res, 403, { error: "permission_denied" });
    }
    return json(res, 200, operationsBookings);
  }
  if (path === "/billing/invoices" && method === "GET") {
    if (!["owner", "accountant"].includes(user.role)) {
      return json(res, 403, { error: "permission_denied" });
    }
    return json(res, 200, operationsInvoices);
  }

  if (path === "/pilot/status" && method === "GET") {
    return json(res, 200, buildPilotStatus());
  }
  if (path === "/pilot/monitoring" && method === "GET") {
    return json(res, 200, buildPilotMonitoring());
  }
  if (path === "/pilot/checklist" && method === "POST") {
    if (user.role !== "owner") {
      return json(res, 403, { error: "pilot_permission_denied" });
    }
    const body = await readBody(req);
    const items = body.items ?? {};
    const scope = body.scope ?? {};
    if (
      PILOT_EVIDENCE_KEYS.some((key) => typeof items[key] !== "string" || !items[key].trim()) ||
      Object.keys(items).some((key) => !PILOT_EVIDENCE_KEYS.includes(key)) ||
      PILOT_SCOPE_KEYS.some((key) => typeof scope[key] !== "string" || !scope[key].trim()) ||
      Object.keys(scope).some((key) => !PILOT_SCOPE_KEYS.includes(key)) ||
      !PILOT_CHANNELS.includes(scope.channel)
    ) {
      return json(res, 422, { error: "pilot_validation_failed" });
    }
    const row = {
      id: nextPilotId(),
      items,
      scope,
      digest: `synthetic-pilot-digest-${pilotChecklists.length + 1}`,
      signed_by: user.id,
      signed_at: NOW,
      item_count: PILOT_EVIDENCE_KEYS.length,
    };
    pilotChecklists.unshift(row);
    return json(res, 200, { checklist: row, readiness: buildPilotStatus() });
  }
  if (path === "/pilot/channels" && method === "POST") {
    if (user.role !== "owner") {
      return json(res, 403, { error: "pilot_permission_denied" });
    }
    const body = await readBody(req);
    const order = body.stage_order;
    if (
      !PILOT_CHANNELS.includes(body.channel) ||
      !Number.isInteger(order) ||
      order < 1 ||
      order > 20 ||
      !["planned", "enabled", "rolled_back"].includes(body.status) ||
      typeof body.evidence_ref !== "string" ||
      !body.evidence_ref.trim()
    ) {
      return json(res, 422, { error: "pilot_validation_failed" });
    }
    const existing = pilotStages.find((stage) => stage.channel === body.channel);
    if (existing && existing.stage_order !== order) {
      return json(res, 409, { error: "pilot_conflict" });
    }
    const lower = pilotStages.filter((stage) => stage.stage_order < order);
    if (lower.length !== order - 1 || lower.some((stage) => stage.status !== "enabled")) {
      return json(res, 409, { error: "pilot_conflict" });
    }
    if (body.status === "enabled" && pilotStages.some((stage) => stage.status === "enabled" && stage.channel !== body.channel)) {
      return json(res, 409, { error: "pilot_conflict" });
    }
    const row = {
      id: existing?.id ?? nextPilotId(),
      channel: body.channel,
      stage_order: order,
      status: body.status,
      evidence_ref: body.evidence_ref.trim(),
      decided_by: user.id,
      decided_at: NOW,
    };
    if (existing) {
      Object.assign(existing, row);
      return json(res, 200, existing);
    }
    pilotStages.push(row);
    return json(res, 200, row);
  }

  return json(res, 404, { error: "not_found" });
}

createServer((req, res) => {
  route(req, res).catch(() => json(res, 500, { error: "mock_error" }));
}).listen(PORT, "127.0.0.1", () => {
  console.log(`[mock-api] ready on http://127.0.0.1:${PORT}`);
});
