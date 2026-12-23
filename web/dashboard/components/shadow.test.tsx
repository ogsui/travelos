import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ShadowGoNoGoForm, ShadowIntakeForm } from "@/components/shadow-forms";
import { ShadowScreen } from "@/components/shadow";
import type { BoundShadowAction, ShadowAction, ShadowActionState, ShadowData } from "@/lib/shadow-state";

const ACTION: ShadowAction = vi.fn(
  async (): Promise<ShadowActionState> => ({ status: "idle" }),
);
const BOUND_ACTION: BoundShadowAction = vi.fn(
  async (): Promise<ShadowActionState> => ({ status: "idle" }),
);

function emptyData(): ShadowData {
  return {
    intakes: [],
    feedback: [],
    reports: [],
    goNoGo: {
      checklist: {
        ready: false,
        items: [
          {
            key: "window_days",
            label: "Shadow window is at least 30 days",
            passed: false,
            detail: "0 day(s) from earliest intake to now",
          },
          {
            key: "no_outbound",
            label: "No outbound audit events in the shadow window",
            passed: true,
            detail: "0 outbound audit event(s) in the shadow window",
          },
        ],
        window_days: 0,
        required_window_days: 30,
        earliest_intake_at: null,
        intake_count: 0,
        required_intakes: 100,
        feedback_count: 0,
        outbound_event_count: 0,
        checked_at: "2026-12-05T09:00:00.000Z",
      },
      history: [],
    },
  };
}

function populatedData(): ShadowData {
  return {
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
    feedback: [
      {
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
      },
    ],
    reports: [
      {
        id: "report-1",
        period_start: "2026-11-16",
        period_end: "2026-11-23",
        content: "# Shadow run weekly review: 2026-11-16 to 2026-11-23\n- Intakes: 1",
        summary: {
          week_start: "2026-11-16",
          week_end: "2026-11-23",
          generated_at: "2026-12-05T09:00:00.000Z",
          intake_count: 1,
          feedback_count: 1,
          feedback_coverage_bps: 10_000,
          missing_feedback_count: 0,
          accuracy_counts: { minor_edits: 1 },
          accuracy_bps: { minor_edits: 10_000 },
          price_stats: [],
          staff_minutes_total: 12,
          measured_time_count: 1,
          system_seconds_total: 90,
          time_saved_seconds_total: 630,
          near_miss_count: 1,
          changed_count: 1,
          outbound_event_count: 0,
          outbound_event_counts: {},
        },
        generated_by: "owner-1",
        generated_at: "2026-12-05T09:00:00.000Z",
      },
    ],
    goNoGo: {
      checklist: {
        ...emptyData().goNoGo.checklist,
        ready: true,
        window_days: 30,
        intake_count: 100,
        feedback_count: 1,
      },
      history: [
        {
          id: "signoff-1",
          decision: "no_go",
          checklist: { ready: false },
          notes: "Synthetic owner notes",
          signed_by: "owner-1",
          signed_at: "2026-12-05T09:00:00.000Z",
        },
      ],
    },
  };
}

describe("ShadowScreen", () => {
  it("shows honest empty states, the checklist and owner-only sign-off", () => {
    render(
      <ShadowScreen
        canSign
        data={emptyData()}
        feedbackAction={BOUND_ACTION}
        goNoGoAction={ACTION}
        intakeAction={ACTION}
        reportAction={ACTION}
      />,
    );

    expect(screen.getByRole("heading", { name: "30-day shadow run", level: 1 })).toBeInTheDocument();
    expect(screen.getByText("No inquiries have been copied into the shadow run yet.")).toBeInTheDocument();
    expect(screen.getByText("No weekly reports have been generated yet.")).toBeInTheDocument();
    expect(screen.getByText("No go/no-go decision has been signed yet.")).toBeInTheDocument();
    expect(screen.getByText("Not ready")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign no-go" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Sign go" })).toBeDisabled();
    expect(screen.getByLabelText("Occurred at (UTC)")).toBeInTheDocument();
  });

  it("shows recorded intakes, feedback, reports, checklist and sign-off history", () => {
    render(
      <ShadowScreen
        canSign
        data={populatedData()}
        feedbackAction={BOUND_ACTION}
        goNoGoAction={ACTION}
        intakeAction={ACTION}
        reportAction={ACTION}
      />,
    );

    expect(screen.getByText("Feedback recorded")).toBeInTheDocument();
    expect(screen.getAllByText("Synthetic staff action").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Synthetic near miss/).length).toBeGreaterThan(0);
    expect(screen.getByText("Week of 2026-11-16 to 2026-11-23")).toBeInTheDocument();
    expect(screen.getByText(/100\.00% coverage/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign go" })).toBeEnabled();
    expect(screen.getByRole("heading", { name: "no_go", level: 4 })).toBeInTheDocument();
    expect(screen.getByText("Synthetic owner notes")).toBeInTheDocument();
  });

  it("hides owner sign-off from non-owner roles", () => {
    render(
      <ShadowScreen
        canSign={false}
        data={populatedData()}
        feedbackAction={BOUND_ACTION}
        goNoGoAction={ACTION}
        intakeAction={ACTION}
        reportAction={ACTION}
      />,
    );

    expect(screen.getByRole("status")).toHaveTextContent("Only the owner can sign");
    expect(screen.queryByRole("button", { name: "Sign go" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Sign no-go" })).not.toBeInTheDocument();
  });
});

describe("shadow forms", () => {
  it("shows a server refusal and keeps the retry available", async () => {
    const user = userEvent.setup();
    const failing: ShadowAction = vi.fn(async (): Promise<ShadowActionState> => ({
      status: "error",
      message: "The go/no-go checklist is not ready, so a go decision cannot be signed yet.",
    }));
    render(<ShadowGoNoGoForm action={failing} canSign ready={false} />);

    await user.click(screen.getByRole("button", { name: "Sign no-go" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("checklist is not ready");
    expect(screen.getByRole("button", { name: "Sign no-go" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Sign go" })).toBeDisabled();
    expect(failing).toHaveBeenCalledTimes(1);
  });

  it("submits a copied inquiry through the bound action", async () => {
    const user = userEvent.setup();
    const failing: ShadowAction = vi.fn(async (): Promise<ShadowActionState> => ({
      status: "error",
      message: "Check the form: some values are missing or invalid.",
    }));
    render(<ShadowIntakeForm action={failing} />);

    await user.selectOptions(screen.getByLabelText("Channel"), "whatsapp");
    await user.type(screen.getByLabelText("External ID"), "synthetic-shadow-42");
    await user.type(screen.getByLabelText("Message body"), "Synthetic shadow inquiry");
    await user.type(screen.getByLabelText("Occurred at (UTC)"), "2026-11-20T09:00");
    await user.click(screen.getByRole("button", { name: "Copy inquiry" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Check the form");
    expect(failing).toHaveBeenCalledTimes(1);
    const submitted = (failing as ReturnType<typeof vi.fn>).mock.calls[0][1] as FormData;
    expect(submitted.get("channel")).toBe("whatsapp");
    expect(submitted.get("external_id")).toBe("synthetic-shadow-42");
    expect(submitted.get("intake_method")).toBe("forwarded");
  });
});
