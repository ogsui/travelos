import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { InboxScreen } from "@/components/inbox";
import type { InboxData } from "@/lib/inbox";
import type { BoundSaveAction } from "@/lib/save";

const ACTION: BoundSaveAction = vi.fn();

function inbox(overrides: Partial<InboxData> = {}): InboxData {
  return {
    selected: "thread-1",
    threads: [
      {
        id: "thread-1",
        short: "abcdef12",
        channel: "whatsapp",
        when: "2026-12-05 08:00 UTC",
        preview: "Please share your travel dates",
        direction: "inbound",
        count: 2,
      },
    ],
    messages: [
      {
        id: "message-1",
        channel: "whatsapp",
        direction: "outbound",
        when: "2026-12-05 09:00 UTC",
        body: "Thank you, we will send options.",
      },
    ],
    drafts: [
      {
        id: "draft-1",
        inquiry: "12345678",
        channel: "whatsapp",
        kind: "clarification",
        status: "draft",
        body: "Could you share your dates?",
        codes: ["start_date"],
        editable: true,
        approval: false,
        created: "2026-12-05 07:00 UTC",
      },
      {
        id: "draft-2",
        inquiry: "87654321",
        channel: "email",
        kind: "acknowledgement",
        status: "draft",
        body: "We received your enquiry.",
        codes: [],
        editable: false,
        approval: true,
        created: "2026-12-04 07:00 UTC",
      },
    ],
    ...overrides,
  };
}

describe("InboxScreen", () => {
  it("shows the thread list, the selected thread and editable drafts", () => {
    render(<InboxScreen inbox={inbox()} saveAction={ACTION} />);

    expect(screen.getByRole("heading", { name: "Inbox", level: 1 })).toBeInTheDocument();
    const threads = screen.getByRole("navigation", { name: "Conversations" });
    expect(within(threads).getByRole("link")).toHaveAttribute(
      "href",
      "/inbox?conversation=thread-1",
    );
    expect(within(threads).getByText("2 messages · last inbound")).toBeInTheDocument();

    const thread = screen.getByRole("region", { name: "Thread thread-1" });
    expect(within(thread).getByText("Thank you, we will send options.")).toBeInTheDocument();

    const drafts = screen.getByRole("region", { name: "Drafts" });
    expect(within(drafts).getByLabelText("Edit message")).toHaveValue(
      "Could you share your dates?",
    );
    expect(within(drafts).getByRole("button", { name: "Save draft" })).toBeInTheDocument();
    expect(
      within(drafts).getByText("This draft has an approval attached, so its wording cannot change here."),
    ).toBeInTheDocument();
    expect(within(drafts).getAllByRole("button", { name: "Save draft" })).toHaveLength(1);
  });

  it("has honest empty states and asks for a thread selection", () => {
    render(
      <InboxScreen
        inbox={inbox({ selected: null, threads: [], messages: [], drafts: [] })}
        saveAction={ACTION}
      />,
    );

    expect(screen.getByText("No messages were recorded.")).toBeInTheDocument();
    expect(screen.getByText("Select a thread to read its messages.")).toBeInTheDocument();
    expect(screen.getByText("No drafts are stored.")).toBeInTheDocument();
  });

  it("explains a read-only draft that is no longer in draft status", () => {
    const data = inbox({
      drafts: [inbox().drafts[1]],
    });
    data.drafts[0] = { ...data.drafts[0], approval: false, status: "approved" };

    render(<InboxScreen inbox={data} saveAction={ACTION} />);

    expect(screen.getByText(/Only drafts in 'draft' status can be edited/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save draft" })).not.toBeInTheDocument();
  });
});
