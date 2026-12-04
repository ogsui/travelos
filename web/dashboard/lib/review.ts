/** Server-side loader and pure view models for the approval review screen. */

import { apiRequest, ApiError } from "@/lib/api";

export type ApiMoney = { paise: number; currency: string };

export type ApiApprovalDetail = {
  id: string;
  action_type: string;
  subject_type: string;
  subject_id: string | null;
  status: string;
  level: string;
  proposed: Record<string, unknown>;
  reason: string | null;
  requires_four_eyes: boolean;
  approvals_needed: number;
  approvals_count: number;
  reviewer_id: string | null;
  second_reviewer_id: string | null;
  expires_at: string | null;
  escalated_at: string | null;
  decided_at: string | null;
  created_at: string;
};

export type ApiSubject = {
  kind: "quote" | "unsupported";
  unsupported_reason: string | null;
  context_visible: boolean;
  quote: {
    state: string;
    expires_at: string;
    requested_revision: number | null;
    revision: {
      number: number;
      total: ApiMoney;
      lines: { kind: string; description: string; amount: ApiMoney }[];
    };
    requested_total: ApiMoney | null;
    requested_total_matches: boolean | null;
    pricing: {
      status: string;
      floor: ApiMoney | null;
      target: ApiMoney | null;
      ceiling: ApiMoney | null;
      recommended: ApiMoney | null;
      customer_price: ApiMoney | null;
      lines: { kind: string; label: string; amount: ApiMoney }[];
      explanation: string[];
      warnings: string[];
      gaps: string[];
      rule_version: number;
      tax_table_version: number;
    };
    diff: {
      previous_number: number;
      current_number: number;
      total_before: ApiMoney;
      total_after: ApiMoney;
      total_delta: ApiMoney;
      itinerary_changed: boolean;
      lines: {
        change: string;
        kind: string;
        description: string;
        before: ApiMoney | null;
        after: ApiMoney | null;
        delta: ApiMoney;
      }[];
    } | null;
    itinerary: {
      trip_kind: string;
      option_tier: string;
      start_date: string;
      end_date: string;
      items: {
        component_type: string;
        supplier: string;
        quantity: number;
        unit_basis: string;
        cost: ApiMoney;
        fare_rules: Record<string, unknown> | null;
      }[];
    };
    channel: string | null;
    purpose: string | null;
  } | null;
  requirement: {
    version: number;
    data: Record<string, unknown>;
    field_confidence: Record<string, number>;
    missing_fields: Record<string, unknown>[];
    created_at: string;
  } | null;
  messages: { channel: string; body: string; occurred_at: string }[] | null;
};

export type FieldView = { name: string; value: string; confidence: number | null; uncertain: boolean };
export type LineView = { label: string; kind: string; amount: string };
export type QuoteView = {
  revision: number;
  state: string;
  expires: string;
  expired: boolean;
  requestedMatches: boolean | null;
  total: string;
  lines: LineView[];
  pricing: {
    status: string;
    bands: { label: string; amount: string }[];
    lines: LineView[];
    notes: string[];
    versions: string;
  };
  diff: {
    from: number;
    to: number;
    before: string;
    after: string;
    delta: string;
    itineraryChanged: boolean;
    lines: { change: string; description: string; delta: string }[];
  } | null;
  items: { type: string; supplier: string; quantity: number; basis: string; cost: string; fare: string | null }[];
};

export type ReviewData = {
  id: string;
  actionType: string;
  status: string;
  level: string;
  fourEyes: boolean;
  approvalsNeeded: number;
  approvalsCount: number;
  requested: string;
  decided: string;
  reason: string | null;
  channel: string | null;
  purpose: string | null;
  note: string | null;
  quote: QuoteView | null;
  fields: FieldView[];
  missing: string[];
  messages: { channel: string; body: string; at: string }[] | null;
  contextHidden: boolean;
  canDecide: boolean;
};

/** Display formatting at the edge only: integer paise, never a float amount. */
export function formatMoney(value: ApiMoney | null): string {
  if (!value) {
    return "—";
  }
  const rupees = Math.floor(value.paise / 100);
  const paise = value.paise % 100;
  return `${value.currency} ${new Intl.NumberFormat("en-IN").format(rupees)}.${String(paise).padStart(2, "0")}`;
}

export function formatWhen(iso: string | null): string {
  if (!iso) {
    return "—";
  }
  const parsed = Date.parse(iso);
  if (Number.isNaN(parsed)) {
    return "—";
  }
  return `${new Date(parsed).toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

export function fieldView(value: unknown): string {
  if (Array.isArray(value)) {
    return value.map((item) => String(item)).join(", ");
  }
  return typeof value === "object" && value !== null ? JSON.stringify(value) : String(value);
}

export function isUncertain(confidence: number | undefined): boolean {
  return confidence === undefined || confidence < 0.7;
}

function quoteView(subject: ApiSubject, now: Date): QuoteView {
  const quote = subject.quote;
  if (!quote) {
    throw new Error("quote view requires a quote subject");
  }
  return {
    revision: quote.revision.number,
    state: quote.state,
    expires: formatWhen(quote.expires_at),
    expired: Date.parse(quote.expires_at) < now.getTime(),
    requestedMatches: quote.requested_total_matches,
    total: formatMoney(quote.revision.total),
    lines: quote.revision.lines.map((line) => ({
      kind: line.kind,
      label: line.description,
      amount: formatMoney(line.amount),
    })),
    pricing: {
      status: quote.pricing.status,
      bands: [
        { label: "Floor", amount: formatMoney(quote.pricing.floor) },
        { label: "Target", amount: formatMoney(quote.pricing.target) },
        { label: "Ceiling", amount: formatMoney(quote.pricing.ceiling) },
        { label: "Recommended", amount: formatMoney(quote.pricing.recommended) },
        { label: "Customer price", amount: formatMoney(quote.pricing.customer_price) },
      ],
      lines: quote.pricing.lines.map((line) => ({
        kind: line.kind,
        label: line.label,
        amount: formatMoney(line.amount),
      })),
      notes: [...quote.pricing.explanation, ...quote.pricing.warnings, ...quote.pricing.gaps],
      versions: `Rules v${quote.pricing.rule_version} · Tax table v${quote.pricing.tax_table_version}`,
    },
    diff: quote.diff
      ? {
          from: quote.diff.previous_number,
          to: quote.diff.current_number,
          before: formatMoney(quote.diff.total_before),
          after: formatMoney(quote.diff.total_after),
          delta: formatMoney(quote.diff.total_delta),
          itineraryChanged: quote.diff.itinerary_changed,
          lines: quote.diff.lines.map((line) => ({
            change: line.change,
            description: line.description,
            delta: formatMoney(line.delta),
          })),
        }
      : null,
    items: quote.itinerary.items.map((item) => ({
      type: item.component_type,
      supplier: item.supplier,
      quantity: item.quantity,
      basis: item.unit_basis,
      cost: formatMoney(item.cost),
      fare: item.fare_rules ? JSON.stringify(item.fare_rules) : null,
    })),
  };
}

function reviewFrom(
  approval: ApiApprovalDetail,
  subject: ApiSubject | null,
  note: string | null,
  now: Date,
): ReviewData {
  return {
    id: approval.id,
    actionType: approval.action_type,
    status: approval.status,
    level: approval.level,
    fourEyes: approval.requires_four_eyes,
    approvalsNeeded: approval.approvals_needed,
    approvalsCount: approval.approvals_count,
    requested: formatWhen(approval.created_at),
    decided: formatWhen(approval.decided_at),
    reason: approval.reason,
    channel: subject?.quote?.channel ?? null,
    purpose: subject?.quote?.purpose ?? null,
    note,
    quote: subject?.quote ? quoteView(subject, now) : null,
    fields: Object.entries(subject?.requirement?.data ?? {}).map(([name, value]) => {
      const confidence = subject?.requirement?.field_confidence[name];
      return {
        name,
        value: fieldView(value),
        confidence: confidence ?? null,
        uncertain: isUncertain(confidence),
      };
    }),
    missing: (subject?.requirement?.missing_fields ?? []).map((item) => fieldView(item)),
    messages:
      subject?.messages?.map((message) => ({
        channel: message.channel,
        body: message.body,
        at: formatWhen(message.occurred_at),
      })) ?? null,
    contextHidden: subject ? !subject.context_visible : false,
    canDecide: approval.status === "pending" && Boolean(subject?.quote),
  };
}

/** Loads the approval and its subject in parallel; fails closed on the approval. */
export async function loadReview(
  token: string,
  id: string,
  now: Date = new Date(),
): Promise<ReviewData> {
  const path = `/approvals/${encodeURIComponent(id)}`;
  const [approvalResult, subjectResult] = await Promise.allSettled([
    apiRequest<ApiApprovalDetail>(path, { token }),
    apiRequest<ApiSubject>(`${path}/subject`, { token }),
  ]);
  if (approvalResult.status === "rejected") {
    throw approvalResult.reason;
  }

  let subject: ApiSubject | null = null;
  let note: string | null = null;
  if (subjectResult.status === "fulfilled") {
    subject = subjectResult.value;
    if (subject.kind === "unsupported") {
      note = subject.unsupported_reason ?? "This approval has no review view yet.";
    }
  } else if (
    subjectResult.reason instanceof ApiError &&
    [404, 409].includes(subjectResult.reason.status)
  ) {
    note = "The review subject is unavailable, so this approval cannot be reviewed here.";
  } else {
    throw subjectResult.reason;
  }

  return reviewFrom(approvalResult.value, subject, note, now);
}

export async function submitDecision(
  token: string,
  id: string,
  decision: "approve" | "reject",
  reason: string | null,
): Promise<void> {
  await apiRequest<void>(`/approvals/${encodeURIComponent(id)}/decision`, {
    method: "POST",
    token,
    body: { decision, reason },
  });
}
