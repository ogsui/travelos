import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  createShadowIntake,
  feedbackForIntake,
  formatPercentBps,
  formatUtc,
  generateShadowReport,
  loadShadowData,
  saveShadowFeedback,
  signShadowGoNoGo,
} from "@/lib/shadow";
import type { ShadowData, ShadowFeedback } from "@/lib/shadow-state";

function response(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  } as unknown as Response;
}

const FEEDBACK: ShadowFeedback = {
  id: "feedback-1",
  intake_id: "intake-1",
  accuracy: "minor_edits",
  actual_action: "Synthetic staff action",
  changed_what: "Synthetic changed line",
  change_reason: "Synthetic reason",
  near_miss: true,
  near_miss_detail: "Synthetic near miss",
  staff_minutes: 12,
  system_seconds: 90,
  staff_total_paise: 100_000,
  system_total_paise: 100_000,
  currency: "INR",
  staff_user_id: "owner-1",
  recorded_at: "2026-11-20T10:00:00.000Z",
};

const DATA: ShadowData = {
  intakes: [
    {
      id: "intake-1",
      channel: "email",
      external_id: "synthetic-shadow-1",
      intake_method: "forwarded",
      occurred_at: "2026-11-20T09:00:00.000Z",
      received_by: "owner-1",
      message_id: "message-1",
      inquiry_id: "inquiry-1",
      created_at: "2026-11-20T09:00:00.000Z",
    },
  ],
  feedback: [FEEDBACK],
  reports: [],
  goNoGo: {
    checklist: {
      ready: false,
      items: [],
      window_days: 1,
      required_window_days: 30,
      earliest_intake_at: "2026-11-20T09:00:00.000Z",
      intake_count: 1,
      required_intakes: 100,
      feedback_count: 1,
      outbound_event_count: 0,
      checked_at: "2026-12-05T09:00:00.000Z",
    },
    history: [],
  },
};

describe("shadow view helpers", () => {
  it("matches feedback to an intake", () => {
    expect(feedbackForIntake(DATA.feedback, "intake-1")).toEqual(FEEDBACK);
    expect(feedbackForIntake(DATA.feedback, "intake-2")).toBeUndefined();
  });

  it("formats UTC timestamps and basis points without inventing data", () => {
    expect(formatUtc(null)).toBe("—");
    expect(formatUtc("2026-11-20T09:05:00.000Z")).toBe("2026-11-20 09:05 UTC");
    expect(formatUtc("not-a-date")).toBe("not-a-date");
    expect(formatPercentBps(10_000)).toBe("100.00%");
    expect(formatPercentBps(5_000)).toBe("50.00%");
    expect(formatPercentBps(3_333)).toBe("33.33%");
    expect(formatPercentBps(0)).toBe("0.00%");
  });
});

describe("shadow API calls", () => {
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

  it("loads intakes, feedback, reports and go/no-go state with the bearer token", async () => {
    fetchMock
      .mockResolvedValueOnce(response(DATA.intakes))
      .mockResolvedValueOnce(response(DATA.feedback))
      .mockResolvedValueOnce(response(DATA.reports))
      .mockResolvedValueOnce(response(DATA.goNoGo));

    const loaded = await loadShadowData("session-token");

    expect(loaded).toEqual(DATA);
    expect(fetchMock).toHaveBeenCalledTimes(4);
    for (const path of [
      "/shadow/intakes",
      "/shadow/feedback",
      "/shadow/reports",
      "/shadow/go-no-go",
    ]) {
      expect(fetchMock).toHaveBeenCalledWith(
        `https://api.example.test${path}`,
        expect.objectContaining({ headers: { Accept: "application/json", Authorization: "Bearer session-token" } }),
      );
    }
  });

  it("fails closed when shadow mode is required", async () => {
    fetchMock.mockResolvedValue(response({ error: "shadow_mode_required" }, 409));
    await expect(loadShadowData("session-token")).rejects.toMatchObject({
      status: 409,
      code: "shadow_mode_required",
    });
  });

  it("posts an intake copy", async () => {
    fetchMock.mockResolvedValueOnce(response({ ...DATA.intakes[0], duplicate: false }));
    const payload = {
      channel: "email",
      external_id: "synthetic-shadow-1",
      body: "Synthetic inquiry",
      occurred_at: "2026-11-20T09:00:00.000Z",
      intake_method: "forwarded",
    };

    const result = await createShadowIntake("session-token", payload);

    expect(result.duplicate).toBe(false);
    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/shadow/intakes",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify(payload),
      }),
    );
  });

  it("posts staff feedback to the selected intake", async () => {
    fetchMock.mockResolvedValueOnce(response(FEEDBACK));
    const payload = {
      accuracy: "minor_edits",
      actual_action: "Synthetic staff action",
      changed_what: "Synthetic changed line",
      change_reason: "Synthetic reason",
      near_miss: true,
      near_miss_detail: "Synthetic near miss",
      staff_minutes: 12,
      system_seconds: 90,
      staff_total_paise: 100_000,
      system_total_paise: 100_000,
      currency: "INR",
    };

    const result = await saveShadowFeedback("session-token", "intake-1", payload);

    expect(result.id).toBe("feedback-1");
    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/shadow/intakes/intake-1/feedback",
      expect.objectContaining({ method: "POST", body: JSON.stringify(payload) }),
    );
  });

  it("posts a weekly report request and owner sign-off", async () => {
    fetchMock
      .mockResolvedValueOnce(response({ report: {}, regenerated: false }))
      .mockResolvedValueOnce(response({ id: "signoff-1", decision: "no_go" }));

    const report = await generateShadowReport("session-token", "2026-11-16");
    expect(report.regenerated).toBe(false);
    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "https://api.example.test/shadow/reports",
      expect.objectContaining({ method: "POST", body: JSON.stringify({ week_start: "2026-11-16" }) }),
    );

    const signed = await signShadowGoNoGo("session-token", "no_go", "Synthetic notes");
    expect(signed.decision).toBe("no_go");
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "https://api.example.test/shadow/go-no-go",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ decision: "no_go", notes: "Synthetic notes" }),
      }),
    );
  });
});
