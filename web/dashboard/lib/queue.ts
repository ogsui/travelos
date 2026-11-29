/** Server-side loaders and pure view-model helpers for the work queue (017b). */

import { apiRequest, ApiError } from "@/lib/api";

export type ApiApproval = {
  id: string;
  action_type: string;
  subject_type: string;
  subject_id: string | null;
  status: string;
  level: string;
  requires_four_eyes: boolean;
  created_at: string;
};

export type ApiHumanTask = {
  id: string;
  task_type: string;
  title: string;
  assignee_role: string | null;
  due_at: string | null;
  priority: string;
  status: string;
  created_at: string;
};

export type ApprovalItem = {
  id: string;
  actionType: string;
  subject: string;
  level: string;
  requiresFourEyes: boolean;
  requested: string;
};

export type TaskItem = {
  id: string;
  taskType: string;
  title: string;
  priority: string;
  assignee: string;
  due: string;
};

export type QueueData = {
  approvals: ApprovalItem[];
  tasks: TaskItem[];
  /** The API refused the task list for this role; approvals still render. */
  tasksDenied: boolean;
};

const DAY_SECONDS = 86_400;
const LONG_RANGE_SECONDS = DAY_SECONDS * 30;

/** First 8 characters of an id, for a stable short reference in a list. */
export function shortId(id: string | null): string {
  return id ? id.slice(0, 8) : "—";
}

/** A coarse duration such as "2 h" or "3 d"; absolute date after 30 days. */
export function duration(iso: string, now: Date): string | null {
  const then = Date.parse(iso);
  if (Number.isNaN(then)) {
    return null;
  }
  const seconds = Math.abs(Math.round((now.getTime() - then) / 1000));
  if (seconds < 60) {
    return "just now";
  }
  if (seconds < 3_600) {
    return `${Math.floor(seconds / 60)} min`;
  }
  if (seconds < DAY_SECONDS) {
    return `${Math.floor(seconds / 3_600)} h`;
  }
  if (seconds < LONG_RANGE_SECONDS) {
    return `${Math.floor(seconds / DAY_SECONDS)} d`;
  }
  return new Date(then).toISOString().slice(0, 10);
}

export function requestedLabel(iso: string, now: Date): string {
  const span = duration(iso, now);
  if (span === null) {
    return "Requested at an unknown time";
  }
  return span === "just now" ? "Requested just now" : `Requested ${span} ago`;
}

export function dueLabel(iso: string | null, now: Date): string {
  if (iso === null) {
    return "No due date";
  }
  const then = Date.parse(iso);
  if (Number.isNaN(then)) {
    return "No due date";
  }
  const span = duration(iso, now);
  if (span === null) {
    return "No due date";
  }
  if (span === "just now") {
    return "Due now";
  }
  return then >= now.getTime() ? `Due in ${span}` : `Overdue by ${span}`;
}

export function toApprovalItem(row: ApiApproval, now: Date): ApprovalItem {
  return {
    id: row.id,
    actionType: row.action_type,
    subject: `${row.subject_type} · ${shortId(row.subject_id)}`,
    level: row.level,
    requiresFourEyes: row.requires_four_eyes,
    requested: requestedLabel(row.created_at, now),
  };
}

export function toTaskItem(row: ApiHumanTask, now: Date): TaskItem {
  return {
    id: row.id,
    taskType: row.task_type,
    title: row.title,
    priority: row.priority,
    assignee: row.assignee_role ?? "Unassigned",
    due: dueLabel(row.due_at, now),
  };
}

/** Pending approvals and open tasks, in parallel. Fails closed on approvals. */
export async function loadQueue(token: string, now: Date = new Date()): Promise<QueueData> {
  // Settle both requests: if approvals fail first, an awaited task request
  // would be left as an unhandled rejection behind the thrown error.
  const [approvalsResult, tasksResult] = await Promise.allSettled([
    apiRequest<ApiApproval[]>("/approvals?status=pending&limit=50", { token }),
    apiRequest<ApiHumanTask[]>("/human-tasks?status=open&limit=50", { token }),
  ]);

  if (approvalsResult.status === "rejected") {
    throw approvalsResult.reason;
  }
  const approvals = approvalsResult.value;

  let tasks: ApiHumanTask[] = [];
  let tasksDenied = false;
  if (tasksResult.status === "fulfilled") {
    tasks = tasksResult.value;
  } else if (tasksResult.reason instanceof ApiError && tasksResult.reason.status === 403) {
    tasksDenied = true;
  } else {
    throw tasksResult.reason;
  }

  return {
    approvals: approvals.map((row) => toApprovalItem(row, now)),
    tasks: tasks.map((row) => toTaskItem(row, now)),
    tasksDenied,
  };
}
