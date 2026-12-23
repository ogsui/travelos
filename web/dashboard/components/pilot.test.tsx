import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { PilotChecklistForm, PilotChannelStageForm } from "@/components/pilot-forms";
import { PilotScreen } from "@/components/pilot";
import type {
  PilotAction,
  PilotActionState,
  PilotMonitoring,
  PilotStatus,
} from "@/lib/pilot-state";

const ACTION: PilotAction = vi.fn(
  async (): Promise<PilotActionState> => ({ status: "idle" }),
);

function status(overrides: Partial<PilotStatus> = {}): PilotStatus {
  return {
    ready: false,
    items: [
      {
        key: "rollback_rehearsed",
        label: "Rollback rehearsed",
        passed: false,
        detail: "No owner evidence reference recorded",
      },
      {
        key: "all_actions_at_a1",
        label: "Every action starts at A1 or A0",
        passed: true,
        detail: "No policy above A1",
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
      {
        action_type: "quote.below_floor",
        default_level: "A0",
        max_level: "A0",
        owner_only: true,
        four_eyes: false,
        stored_level: "A1",
        decision: "deny",
        verified: false,
      },
    ],
    ...overrides,
  };
}

function monitoring(): PilotMonitoring {
  return {
    window_days: 14,
    period_start: "2026-12-09",
    period_end: "2026-12-23",
    pending_approvals: 1,
    decided_approvals: 3,
    open_human_tasks: 2,
    open_ops_alerts: 0,
    outbound_audit_events: { "quote.sent": 2 },
    auto_approved_locked_actions: 0,
    active_channel_flags: [],
    checklist_ready: false,
    incident_free: null,
    incident_free_note: "Owner review required; no automatic incident verdict.",
  };
}

describe("PilotScreen", () => {
  it("shows readiness gates, locked verification and unmeasured incident verdict", () => {
    render(
      <PilotScreen
        canSign
        checklistAction={ACTION}
        monitoring={monitoring()}
        stageAction={ACTION}
        status={status()}
      />,
    );

    expect(
      screen.getByRole("heading", { name: "Live pilot readiness & monitoring", level: 1 }),
    ).toBeInTheDocument();
    expect(screen.getByText("Not ready")).toBeInTheDocument();
    expect(screen.getByText("No owner go-live checklist has been signed yet.")).toBeInTheDocument();
    expect(screen.getByText("Unverified LOCKED actions: quote.below_floor")).toBeInTheDocument();
    expect(screen.getByText("No channel stage has been recorded yet.")).toBeInTheDocument();
    expect(
      screen.getAllByText(/Owner review required; no automatic incident verdict/).length,
    ).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "Sign go-live checklist" })).toBeInTheDocument();
  });

  it("hides owner evidence forms from non-owner roles", () => {
    render(
      <PilotScreen
        canSign={false}
        checklistAction={ACTION}
        monitoring={monitoring()}
        stageAction={ACTION}
        status={status()}
      />,
    );

    expect(screen.getByRole("status")).toHaveTextContent("Only the owner can sign");
    expect(screen.queryByRole("button", { name: "Sign go-live checklist" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Record stage" })).not.toBeInTheDocument();
  });
});

describe("pilot forms", () => {
  it("shows the API refusal and keeps the retry available", async () => {
    const user = userEvent.setup();
    const failing: PilotAction = vi.fn(async (): Promise<PilotActionState> => ({
      status: "error",
      message: "That channel stage conflicts with the recorded rollout order.",
    }));
    render(<PilotChannelStageForm action={failing} />);

    await user.selectOptions(screen.getByLabelText("Status"), "enabled");
    await user.type(screen.getByLabelText("Evidence reference"), "synthetic-ref");
    await user.click(screen.getByRole("button", { name: "Record stage" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("conflicts with the recorded rollout order");
    expect(screen.getByRole("button", { name: "Record stage" })).toBeInTheDocument();
    const submitted = (failing as ReturnType<typeof vi.fn>).mock.calls[0][1] as FormData;
    expect(submitted.get("channel")).toBe("email");
    expect(submitted.get("stage_order")).toBe("1");
    expect(submitted.get("status")).toBe("enabled");
  });
});
