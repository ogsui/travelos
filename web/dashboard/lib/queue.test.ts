import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  dueLabel,
  duration,
  loadQueue,
  requestedLabel,
  shortId,
  type ApiApproval,
  type ApiHumanTask,
} from "@/lib/queue";

const NOW = new Date("2026-11-29T10:00:00.000Z");

function fakeResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  } as unknown as Response;
}

function approval(overrides: Partial<ApiApproval> = {}): ApiApproval {
  return {
    id: "01930000-0000-7000-8000-000000000001",
    action_type: "quote.send",
    subject_type: "quote",
    subject_id: "01930000-0000-7000-8000-0000000000aa",
    status: "pending",
    level: "A1",
    requires_four_eyes: false,
    created_at: "2026-11-29T08:00:00.000Z",
    ...overrides,
  };
}

function task(overrides: Partial<ApiHumanTask> = {}): ApiHumanTask {
  return {
    id: "01930000-0000-7000-8000-000000000002",
    task_type: "conversation.handoff",
    title: "Customer asked for a refund",
    assignee_role: "agent",
    due_at: null,
    priority: "high",
    status: "open",
    created_at: "2026-11-29T09:00:00.000Z",
    ...overrides,
  };
}

describe("queue formatting", () => {
  it("uses coarse durations and an absolute date for old timestamps", () => {
    expect(duration("2026-11-29T09:59:30.000Z", NOW)).toBe("just now");
    expect(duration("2026-11-29T09:58:00.000Z", NOW)).toBe("2 min");
    expect(duration("2026-11-29T07:00:00.000Z", NOW)).toBe("3 h");
    expect(duration("2026-11-26T10:00:00.000Z", NOW)).toBe("3 d");
    expect(duration("2026-10-01T10:00:00.000Z", NOW)).toBe("2026-10-01");
    expect(duration("not-a-date", NOW)).toBeNull();
  });

  it("labels a request time in the past", () => {
    expect(requestedLabel("2026-11-29T09:59:30.000Z", NOW)).toBe("Requested just now");
    expect(requestedLabel("2026-11-29T07:00:00.000Z", NOW)).toBe("Requested 3 h ago");
    expect(requestedLabel("not-a-date", NOW)).toBe("Requested at an unknown time");
  });

  it("distinguishes due, overdue and undated tasks", () => {
    expect(dueLabel(null, NOW)).toBe("No due date");
    expect(dueLabel("not-a-date", NOW)).toBe("No due date");
    expect(dueLabel("2026-11-29T12:00:00.000Z", NOW)).toBe("Due in 2 h");
    expect(dueLabel("2026-11-29T07:00:00.000Z", NOW)).toBe("Overdue by 3 h");
    expect(dueLabel("2026-11-29T10:00:10.000Z", NOW)).toBe("Due now");
  });

  it("shortens ids without inventing one", () => {
    expect(shortId("01930000-0000-7000-8000-0000000000aa")).toBe("01930000");
    expect(shortId(null)).toBe("—");
  });
});

describe("loadQueue", () => {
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

  it("loads pending approvals and open tasks in parallel and maps them", async () => {
    fetchMock
      .mockResolvedValueOnce(fakeResponse([approval({ requires_four_eyes: true })]))
      .mockResolvedValueOnce(fakeResponse([task()]));

    const queue = await loadQueue("session-token", NOW);

    expect(fetchMock).toHaveBeenCalledTimes(2);
    const urls = fetchMock.mock.calls.map((call) => (call as unknown[])[0]);
    expect(urls).toEqual([
      "https://api.example.test/approvals?status=pending&limit=50",
      "https://api.example.test/human-tasks?status=open&limit=50",
    ]);
    const headers = (fetchMock.mock.calls[0] as unknown[])[1] as RequestInit;
    expect(headers.headers).toMatchObject({ Authorization: "Bearer session-token" });

    expect(queue.tasksDenied).toBe(false);
    expect(queue.approvals).toEqual([
      {
        id: "01930000-0000-7000-8000-000000000001",
        actionType: "quote.send",
        subject: "quote · 01930000",
        level: "A1",
        requiresFourEyes: true,
        requested: "Requested 2 h ago",
      },
    ]);
    expect(queue.tasks).toEqual([
      {
        id: "01930000-0000-7000-8000-000000000002",
        taskType: "conversation.handoff",
        title: "Customer asked for a refund",
        priority: "high",
        assignee: "agent",
        due: "No due date",
      },
    ]);
  });

  it("keeps approvals when the API denies the task list to this role", async () => {
    fetchMock
      .mockResolvedValueOnce(fakeResponse([approval()]))
      .mockResolvedValueOnce(fakeResponse({ error: "permission_denied" }, 403));

    const queue = await loadQueue("session-token", NOW);

    expect(queue.approvals).toHaveLength(1);
    expect(queue.tasks).toEqual([]);
    expect(queue.tasksDenied).toBe(true);
  });

  it("fails closed when approvals cannot be loaded", async () => {
    fetchMock
      .mockResolvedValueOnce(fakeResponse({ error: "internal_server_error" }, 500))
      .mockResolvedValueOnce(fakeResponse([]));

    await expect(loadQueue("session-token", NOW)).rejects.toMatchObject({
      status: 500,
      code: "internal_server_error",
    });
  });

  it("fails closed when the task list fails for a reason other than permission", async () => {
    fetchMock
      .mockResolvedValueOnce(fakeResponse([]))
      .mockResolvedValueOnce(fakeResponse({ error: "api_unavailable" }, 503));

    await expect(loadQueue("session-token", NOW)).rejects.toMatchObject({ status: 503 });
  });

  it("rejects with the approvals error even when both calls fail", async () => {
    fetchMock
      .mockResolvedValueOnce(fakeResponse({ error: "internal_server_error" }, 500))
      .mockResolvedValueOnce(fakeResponse({ error: "api_unavailable" }, 503));

    await expect(loadQueue("session-token", NOW)).rejects.toMatchObject({
      status: 500,
      code: "internal_server_error",
    });
  });
});
