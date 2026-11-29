import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ApprovalQueue, HumanTaskQueue } from "@/components/queue";
import type { ApprovalItem, TaskItem } from "@/lib/queue";

const APPROVALS: ApprovalItem[] = [
  {
    id: "approval-1",
    actionType: "quote.send",
    subject: "quote · 01930000",
    level: "A1",
    requiresFourEyes: true,
    requested: "Requested 2 h ago",
  },
  {
    id: "approval-2",
    actionType: "crm.merge.apply",
    subject: "customer · 01930001",
    level: "A2",
    requiresFourEyes: false,
    requested: "Requested just now",
  },
];

const TASKS: TaskItem[] = [
  {
    id: "task-1",
    taskType: "conversation.handoff",
    title: "Customer asked for a refund",
    priority: "urgent",
    assignee: "agent",
    due: "Overdue by 3 h",
  },
  {
    id: "task-2",
    taskType: "outbox.dead_letter",
    title: "Outbox event could not be delivered",
    priority: "normal",
    assignee: "admin",
    due: "No due date",
  },
];

describe("ApprovalQueue", () => {
  it("lists waiting approvals with their level and two-person flag", () => {
    render(<ApprovalQueue items={APPROVALS} />);

    const section = screen.getByRole("region", { name: "Approvals waiting" });
    expect(within(section).getByText("2")).toBeInTheDocument();
    expect(within(section).getByText("quote.send")).toBeInTheDocument();
    expect(within(section).getByText("Level A1")).toBeInTheDocument();
    expect(within(section).getByText("Two-person")).toBeInTheDocument();
    expect(within(section).getByText("quote · 01930000")).toBeInTheDocument();
    expect(within(section).getByText("Requested 2 h ago")).toBeInTheDocument();

    // Only the four-eyes row carries the extra badge.
    expect(within(section).getAllByText("Two-person")).toHaveLength(1);
  });

  it("says so when nothing is waiting", () => {
    render(<ApprovalQueue items={[]} />);

    expect(screen.getByText("Nothing is waiting for approval.")).toBeInTheDocument();
  });
});

describe("HumanTaskQueue", () => {
  it("lists tasks with priority, assignee and due state", () => {
    render(<HumanTaskQueue denied={false} items={TASKS} />);

    const section = screen.getByRole("region", { name: "Open tasks" });
    expect(within(section).getByText("2")).toBeInTheDocument();
    expect(within(section).getByText("Customer asked for a refund")).toBeInTheDocument();
    expect(within(section).getByText("urgent")).toHaveClass("pill-urgent");
    expect(within(section).getByText("agent · Overdue by 3 h")).toBeInTheDocument();
    expect(within(section).getByText("admin · No due date")).toBeInTheDocument();
  });

  it("shows an empty state and never a fake count", () => {
    render(<HumanTaskQueue denied={false} items={[]} />);

    expect(screen.getByText("No open tasks.")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Open tasks" })).toBeInTheDocument();
  });

  it("explains a role denial instead of pretending the queue is empty", () => {
    render(<HumanTaskQueue denied items={[]} />);

    expect(screen.getByText("Your role cannot see the task queue.")).toBeInTheDocument();
    expect(screen.queryByText("No open tasks.")).not.toBeInTheDocument();
  });
});
