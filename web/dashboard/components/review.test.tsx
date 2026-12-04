import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { DecisionForm } from "@/components/decision-form";
import { ReviewScreen } from "@/components/review";
import type { DecisionState } from "@/lib/decision";
import type { ReviewData } from "@/lib/review";

function review(overrides: Partial<ReviewData> = {}): ReviewData {
  return {
    id: "01940000-0000-7000-8000-000000000001",
    actionType: "quote.send",
    status: "pending",
    level: "A1",
    fourEyes: true,
    approvalsNeeded: 2,
    approvalsCount: 1,
    requested: "2026-12-04 08:00 UTC",
    decided: "—",
    reason: null,
    channel: "email",
    purpose: "transactional",
    note: null,
    canDecide: true,
    contextHidden: false,
    quote: {
      revision: 2,
      state: "PENDING_APPROVAL",
      expires: "2026-12-01 00:00 UTC",
      expired: true,
      requestedMatches: false,
      total: "INR 1,084.00",
      lines: [{ kind: "supplier", label: "Supplier cost", amount: "INR 1,000.00" }],
      pricing: {
        status: "ok",
        bands: [{ label: "Customer price", amount: "INR 1,084.00" }],
        lines: [{ kind: "margin", label: "Agency margin", amount: "INR 84.00" }],
        notes: ["Rounded to the nearest rupee"],
        versions: "Rules v3 · Tax table v4",
      },
      diff: {
        from: 1,
        to: 2,
        before: "INR 1,000.00",
        after: "INR 1,084.00",
        delta: "INR 84.00",
        itineraryChanged: false,
        lines: [{ change: "changed", description: "Hotel", delta: "INR 84.00" }],
      },
      items: [
        {
          type: "flight",
          supplier: "MockAir",
          quantity: 2,
          basis: "traveller",
          cost: "INR 1,000.00",
          fare: '{"cancellation":{"refundable":true}}',
        },
      ],
    },
    fields: [
      { name: "destinations", value: "Goa", confidence: 0.91, uncertain: false },
      { name: "adults", value: "2", confidence: 0.4, uncertain: true },
    ],
    missing: ['{"field":"start_date"}'],
    messages: [{ channel: "whatsapp", body: "Goa trip please", at: "2026-12-03 09:00 UTC" }],
    ...overrides,
  };
}

describe("ReviewScreen", () => {
  it("shows the stored price, diff, fare rules and uncertain extraction", () => {
    render(<ReviewScreen action={vi.fn()} review={review()} />);

    expect(screen.getByRole("heading", { name: "quote.send", level: 1 })).toBeInTheDocument();
    const price = screen.getByRole("region", { name: "Quote and price breakdown" });
    expect(within(price).getAllByText("INR 1,084.00").length).toBeGreaterThan(0);
    expect(within(price).getByText("Agency margin")).toBeInTheDocument();
    expect(within(price).getByText("2026-12-01 00:00 UTC — already expired")).toBeInTheDocument();
    expect(within(price).getByText("No — check before deciding")).toBeInTheDocument();

    const diff = screen.getByRole("region", { name: "What changed in revision 2" });
    expect(within(diff).getByText("changed")).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Itinerary and supplier fare rules" })).getByText(/Supplier-stated/)).toBeInTheDocument();

    const context = screen.getByRole("region", { name: "Original message vs extracted requirement" });
    expect(within(context).getByText("low confidence")).toBeInTheDocument();
    expect(within(context).getByText(/Missing:/)).toBeInTheDocument();
    expect(within(context).getByText("Goa trip please")).toBeInTheDocument();

    expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reject" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Back to queue" })).toBeInTheDocument();
  });

  it("disables decisions and says why the subject is unavailable", () => {
    render(
      <ReviewScreen
        action={vi.fn()}
        review={review({
          note: "Only quote approvals have a review view so far.",
          quote: null,
          canDecide: false,
        })}
      />,
    );

    expect(screen.getByRole("heading", { name: "Review view unavailable" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
  });

  it("withholds the conversation from roles without CRM access", () => {
    render(
      <ReviewScreen
        action={vi.fn()}
        review={review({ contextHidden: true, fields: [], missing: [], messages: null })}
      />,
    );

    expect(screen.getByText(/cannot see the customer conversation/)).toBeInTheDocument();
    expect(screen.queryByText("Goa trip please")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
  });
});

describe("DecisionForm", () => {
  it("offers approve and reject with a reason field", () => {
    render(<DecisionForm action={vi.fn()} />);

    expect(screen.getByLabelText("Reason")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reject" })).toBeInTheDocument();
    expect(screen.getByText(/A reason is required to reject/)).toBeInTheDocument();
  });

  it("shows the API refusal as an alert", async () => {
    const user = userEvent.setup();
    const action = vi.fn(
      async (_previous: DecisionState): Promise<DecisionState> => ({
        status: "error",
        message: "You cannot decide your own request.",
      }),
    );

    render(<DecisionForm action={action} />);
    await user.click(screen.getByRole("button", { name: "Reject" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("You cannot decide your own request.");
  });

  it("keeps a typed reason after a failed decision so it can be retried", async () => {
    const user = userEvent.setup();
    const action = vi.fn(
      async (_previous: DecisionState, formData: FormData): Promise<DecisionState> => {
        if (!formData.get("reason")) {
          return { status: "error", message: "A reason is required to reject." };
        }
        return { status: "error", message: "The API refused the decision (approval_not_pending)." };
      },
    );

    render(<DecisionForm action={action} />);
    const reason = screen.getByLabelText("Reason");
    await user.type(reason, "Synthetic rejection reason");
    await user.click(screen.getByRole("button", { name: "Reject" }));
    expect(await screen.findByText(/approval_not_pending/)).toBeInTheDocument();
    expect(reason).toHaveValue("Synthetic rejection reason");
  });
});
