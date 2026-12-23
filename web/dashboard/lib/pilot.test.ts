import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  loadPilotMonitoring,
  loadPilotStatus,
  recordPilotChannelStage,
  signPilotChecklist,
} from "@/lib/pilot";
import type { PilotMonitoring, PilotStatus } from "@/lib/pilot-state";

function response(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  } as unknown as Response;
}

const STATUS: PilotStatus = {
  ready: false,
  items: [
    {
      key: "rollback_rehearsed",
      label: "Rollback rehearsed",
      passed: false,
      detail: "No owner evidence reference recorded",
    },
  ],
  missing: ["rollback_rehearsed"],
  locked_violations: [],
  autonomy_violations: [],
  checklist: null,
  channels: [],
  locked_actions: [
    {
      action_type: "booking.confirm",
      default_level: "A1",
      max_level: "A1",
      owner_only: false,
      four_eyes: false,
      stored_level: null,
      decision: "needs_approval",
      verified: true,
    },
  ],
};

const MONITORING: PilotMonitoring = {
  window_days: 14,
  period_start: "2026-12-09",
  period_end: "2026-12-23",
  pending_approvals: 2,
  decided_approvals: 5,
  open_human_tasks: 1,
  open_ops_alerts: 0,
  outbound_audit_events: { "quote.sent": 1 },
  auto_approved_locked_actions: 0,
  active_channel_flags: [],
  checklist_ready: false,
  incident_free: null,
  incident_free_note: "Owner review required; no automatic incident verdict.",
};

describe("pilot API calls", () => {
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

  it("loads status and monitoring with the bearer token", async () => {
    fetchMock
      .mockResolvedValueOnce(response(STATUS))
      .mockResolvedValueOnce(response(MONITORING));

    expect(await loadPilotStatus("session-token")).toEqual(STATUS);
    expect(await loadPilotMonitoring("session-token")).toEqual(MONITORING);
    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/pilot/status",
      expect.objectContaining({ headers: { Accept: "application/json", Authorization: "Bearer session-token" } }),
    );
    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/pilot/monitoring",
      expect.objectContaining({ headers: { Accept: "application/json", Authorization: "Bearer session-token" } }),
    );
  });

  it("fails closed when the API refuses the checklist", async () => {
    fetchMock.mockResolvedValue(response({ error: "pilot_validation_failed" }, 422));
    await expect(
      signPilotChecklist("session-token", {}, { channel: "email" }),
    ).rejects.toMatchObject({ status: 422, code: "pilot_validation_failed" });
  });

  it("posts go-live evidence and channel stage records", async () => {
    fetchMock
      .mockResolvedValueOnce(response({ checklist: { id: "checklist-1" }, readiness: STATUS }))
      .mockResolvedValueOnce(response({ channel: "email", stage_order: 1, status: "enabled" }));

    const result = await signPilotChecklist(
      "session-token",
      { rollback_rehearsed: "synthetic-ref" },
      { channel: "email" },
    );
    expect(result.checklist.id).toBe("checklist-1");
    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "https://api.example.test/pilot/checklist",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          items: { rollback_rehearsed: "synthetic-ref" },
          scope: { channel: "email" },
        }),
      }),
    );

    const stage = await recordPilotChannelStage("session-token", {
      channel: "email",
      stage_order: 1,
      status: "enabled",
      evidence_ref: "synthetic-ref",
    });
    expect(stage.status).toBe("enabled");
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "https://api.example.test/pilot/channels",
      expect.objectContaining({ method: "POST" }),
    );
  });
});
