import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api";
import {
  fieldView,
  formatMoney,
  formatWhen,
  isUncertain,
  loadReview,
  submitDecision,
  type ApiApprovalDetail,
  type ApiSubject,
} from "@/lib/review";

const NOW = new Date("2026-12-04T10:00:00.000Z");
const ID = "01940000-0000-7000-8000-000000000001";

function response(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  } as unknown as Response;
}

function approval(): ApiApprovalDetail {
  return {
    id: ID,
    action_type: "quote.send",
    subject_type: "quote",
    subject_id: "01940000-0000-7000-8000-0000000000aa",
    status: "pending",
    level: "A1",
    proposed: {},
    reason: null,
    requires_four_eyes: true,
    approvals_needed: 2,
    approvals_count: 1,
    reviewer_id: null,
    second_reviewer_id: null,
    expires_at: null,
    escalated_at: null,
    decided_at: null,
    created_at: "2026-12-04T08:00:00.000Z",
  };
}

function subject(): ApiSubject {
  return {
    kind: "quote",
    unsupported_reason: null,
    context_visible: true,
    quote: {
      state: "PENDING_APPROVAL",
      expires_at: "2026-12-01T00:00:00.000Z",
      requested_revision: 2,
      revision: {
        number: 2,
        total: { paise: 108_400, currency: "INR" },
        lines: [
          {
            kind: "supplier",
            description: "Supplier cost",
            amount: { paise: 100_000, currency: "INR" },
          },
        ],
      },
      requested_total: { paise: 108_400, currency: "INR" },
      requested_total_matches: true,
      pricing: {
        status: "ok",
        floor: { paise: 103_000, currency: "INR" },
        target: { paise: 104_000, currency: "INR" },
        ceiling: { paise: 110_000, currency: "INR" },
        recommended: { paise: 105_000, currency: "INR" },
        customer_price: { paise: 108_400, currency: "INR" },
        lines: [
          {
            kind: "margin",
            label: "Agency margin",
            amount: { paise: 8_400, currency: "INR" },
          },
        ],
        explanation: ["Rounded to the nearest rupee"],
        warnings: [],
        gaps: [],
        rule_version: 3,
        tax_table_version: 4,
      },
      diff: {
        previous_number: 1,
        current_number: 2,
        total_before: { paise: 100_000, currency: "INR" },
        total_after: { paise: 108_400, currency: "INR" },
        total_delta: { paise: 8_400, currency: "INR" },
        itinerary_changed: false,
        lines: [
          {
            change: "changed",
            kind: "supplier",
            description: "Hotel",
            before: { paise: 100_000, currency: "INR" },
            after: { paise: 108_400, currency: "INR" },
            delta: { paise: 8_400, currency: "INR" },
          },
        ],
      },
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
            cost: { paise: 100_000, currency: "INR" },
            fare_rules: { cancellation: { refundable: true } },
          },
        ],
      },
      channel: "email",
      purpose: "transactional",
    },
    requirement: {
      version: 2,
      data: { destinations: ["Goa"], adults: 2 },
      field_confidence: { destinations: 0.91, adults: 0.4 },
      missing_fields: [{ field: "start_date" }],
      created_at: "2026-12-03T10:00:00.000Z",
    },
    messages: [{ channel: "whatsapp", body: "Goa trip please", occurred_at: "2026-12-03T09:00:00.000Z" }],
  };
}

describe("review formatting", () => {
  it("formats exact paise without floats", () => {
    expect(formatMoney({ paise: 108_400, currency: "INR" })).toBe("INR 1,084.00");
    expect(formatMoney({ paise: 5, currency: "INR" })).toBe("INR 0.05");
    expect(formatMoney(null)).toBe("—");
  });

  it("handles missing or broken timestamps", () => {
    expect(formatWhen(null)).toBe("—");
    expect(formatWhen("not-a-date")).toBe("—");
    expect(formatWhen("2026-12-04T08:00:00.000Z")).toBe("2026-12-04 08:00 UTC");
  });

  it("renders extracted values and marks low confidence", () => {
    expect(fieldView(["Goa", "Goa"])).toBe("Goa, Goa");
    expect(fieldView({ field: "start_date" })).toBe('{"field":"start_date"}');
    expect(isUncertain(0.9)).toBe(false);
    expect(isUncertain(0.4)).toBe(true);
    expect(isUncertain(undefined)).toBe(true);
  });
});

describe("loadReview", () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    vi.stubEnv("API_BASE_URL", "https://api.example.test");
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it("maps the approval and its exact subject for the reviewer", async () => {
    fetchMock.mockResolvedValueOnce(response(approval())).mockResolvedValueOnce(response(subject()));

    const review = await loadReview("session-token", ID, NOW);

    expect(fetchMock.mock.calls.map((call) => (call as unknown[])[0])).toEqual([
      `https://api.example.test/approvals/${ID}`,
      `https://api.example.test/approvals/${ID}/subject`,
    ]);
    expect((fetchMock.mock.calls[0] as unknown[])[1]).toMatchObject({
      headers: { Authorization: "Bearer session-token" },
    });
    expect(review.canDecide).toBe(true);
    expect(review.level).toBe("A1");
    expect(review.approvalsCount).toBe(1);
    expect(review.approvalsNeeded).toBe(2);
    expect(review.quote?.revision).toBe(2);
    expect(review.quote?.total).toBe("INR 1,084.00");
    expect(review.quote?.expired).toBe(true);
    expect(review.quote?.requestedMatches).toBe(true);
    expect(review.quote?.pricing.bands).toHaveLength(5);
    expect(review.quote?.pricing.lines[0].kind).toBe("margin");
    expect(review.quote?.pricing.versions).toBe("Rules v3 · Tax table v4");
    expect(review.quote?.diff?.from).toBe(1);
    expect(review.quote?.items[0].fare).toContain("refundable");
    expect(review.fields).toEqual([
      { name: "destinations", value: "Goa", confidence: 0.91, uncertain: false },
      { name: "adults", value: "2", confidence: 0.4, uncertain: true },
    ]);
    expect(review.missing).toEqual(['{"field":"start_date"}']);
    expect(review.messages?.[0].body).toBe("Goa trip please");
  });

  it("keeps the approval but disables decisions for an unsupported subject", async () => {
    fetchMock
      .mockResolvedValueOnce(response(approval()))
      .mockResolvedValueOnce(
        response({
          kind: "unsupported",
          unsupported_reason: "Only quote approvals have a review view so far.",
          context_visible: false,
          quote: null,
          requirement: null,
          messages: null,
        }),
      );

    const review = await loadReview("session-token", ID, NOW);

    expect(review.actionType).toBe("quote.send");
    expect(review.quote).toBeNull();
    expect(review.canDecide).toBe(false);
    expect(review.note).toContain("Only quote approvals");
  });

  it("degrades on a missing subject but fails closed on other errors", async () => {
    fetchMock
      .mockResolvedValueOnce(response(approval()))
      .mockResolvedValueOnce(response({ error: "subject_unavailable" }, 409));
    const degraded = await loadReview("session-token", ID, NOW);
    expect(degraded.note).toContain("subject is unavailable");
    expect(degraded.canDecide).toBe(false);

    fetchMock
      .mockResolvedValueOnce(response({ error: "approval_not_found" }, 404))
      .mockResolvedValueOnce(response(subject()));
    await expect(loadReview("session-token", ID, NOW)).rejects.toBeInstanceOf(ApiError);

    fetchMock
      .mockResolvedValueOnce(response(approval()))
      .mockResolvedValueOnce(response({ error: "internal_server_error" }, 500));
    await expect(loadReview("session-token", ID, NOW)).rejects.toMatchObject({ status: 500 });
  });
});

describe("submitDecision", () => {
  it("posts the decision and reason with a bearer token", async () => {
    const fetchMock = vi.fn().mockResolvedValue(response({}));
    vi.stubGlobal("fetch", fetchMock);
    vi.stubEnv("API_BASE_URL", "https://api.example.test");

    await submitDecision("session-token", ID, "reject", "Price changed");

    expect(fetchMock).toHaveBeenCalledWith(
      `https://api.example.test/approvals/${ID}/decision`,
      expect.objectContaining({
        method: "POST",
        headers: expect.objectContaining({
          Authorization: "Bearer session-token",
          "Content-Type": "application/json",
        }),
        body: JSON.stringify({ decision: "reject", reason: "Price changed" }),
      }),
    );
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });
});
