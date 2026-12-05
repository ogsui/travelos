import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  groupThreads,
  loadInbox,
  preview,
  shortId,
  toDraft,
  updateDraft,
  type ApiDraft,
  type ApiMessage,
} from "@/lib/inbox";

const THREAD = "01950000-0000-7000-8000-000000000001";

function response(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  } as unknown as Response;
}

function message(overrides: Partial<ApiMessage> = {}): ApiMessage {
  return {
    id: "01950000-0000-7000-8000-0000000000aa",
    conversation_id: THREAD,
    customer_id: null,
    contact_id: null,
    channel: "whatsapp",
    direction: "inbound",
    body: "Please share your travel dates",
    media_refs: [],
    template_id: null,
    status: "received",
    occurred_at: "2026-12-05T08:00:00.000Z",
    ...overrides,
  };
}

function draft(overrides: Partial<ApiDraft> = {}): ApiDraft {
  return {
    id: "01950000-0000-7000-8000-0000000000bb",
    inquiry_id: "01950000-0000-7000-8000-0000000000cc",
    conversation_id: THREAD,
    contact_id: null,
    approval_id: null,
    channel: "whatsapp",
    kind: "clarification",
    body: "Namaste! Could you share your dates?",
    question_codes: ["start_date"],
    status: "draft",
    created_at: "2026-12-05T07:00:00.000Z",
    sent_at: null,
    editable: true,
    ...overrides,
  };
}

describe("inbox formatting", () => {
  it("shortens ids and previews without leaking line breaks", () => {
    expect(shortId(THREAD)).toBe("01950000");
    expect(preview("  a\n b \t c ")).toBe("a b c");
    expect(preview("x".repeat(130))).toHaveLength(121);
  });

  it("groups messages by conversation, newest first, with a count", () => {
    const threads = groupThreads([
      message({ body: "newest" }),
      message({ body: "older" }),
      message({ conversation_id: "other-thread", body: "another" }),
    ]);

    expect(threads.map((item) => [item.short, item.preview, item.count])).toEqual([
      ["01950000", "newest", 2],
      ["other-th", "another", 1],
    ]);
  });

  it("maps the server's editable flag and approval state", () => {
    expect(toDraft(draft())).toMatchObject({ editable: true, approval: false, inquiry: "01950000" });
    expect(toDraft(draft({ editable: false, approval_id: "approved-id" }))).toMatchObject({
      editable: false,
      approval: true,
    });
  });
});

describe("loadInbox", () => {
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

  it("loads threads, drafts and one thread in parallel", async () => {
    fetchMock
      .mockResolvedValueOnce(response([message({ body: "newest" }), message({ body: "older" })]))
      .mockResolvedValueOnce(response([draft()]))
      .mockResolvedValueOnce(
        response([
          message({ body: "newest" }),
          message({ id: "older-id", body: "older", direction: "outbound" }),
        ]),
      );

    const inbox = await loadInbox("session-token", THREAD);

    expect(fetchMock.mock.calls.map((call) => (call as unknown[])[0])).toEqual([
      "https://api.example.test/crm/timeline?limit=100",
      "https://api.example.test/drafts?limit=50",
      `https://api.example.test/crm/timeline?conversation_id=${THREAD}&limit=50`,
    ]);
    expect((fetchMock.mock.calls[0] as unknown[])[1]).toMatchObject({
      headers: { Authorization: "Bearer session-token" },
    });
    expect(inbox.selected).toBe(THREAD);
    expect(inbox.threads).toHaveLength(1);
    expect(inbox.threads[0].count).toBe(2);
    expect(inbox.messages.map((item) => item.body)).toEqual(["older", "newest"]);
    expect(inbox.drafts[0].editable).toBe(true);
  });

  it("does not request a detail thread when none is selected", async () => {
    fetchMock.mockResolvedValueOnce(response([])).mockResolvedValueOnce(response([]));

    const inbox = await loadInbox("session-token");

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(inbox.selected).toBeNull();
    expect(inbox.messages).toEqual([]);
  });

  it("fails closed when the API refuses any part", async () => {
    fetchMock
      .mockResolvedValueOnce(response([message()]))
      .mockResolvedValueOnce(response({ error: "permission_denied" }, 403));

    await expect(loadInbox("session-token")).rejects.toMatchObject({ status: 403 });
  });
});

describe("updateDraft", () => {
  it("patches the body with the session token", async () => {
    const fetchMock = vi.fn().mockResolvedValue(response({}));
    vi.stubGlobal("fetch", fetchMock);
    vi.stubEnv("API_BASE_URL", "https://api.example.test");

    await updateDraft("session-token", "draft-id", "A revised message");

    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/drafts/draft-id",
      expect.objectContaining({
        method: "PATCH",
        headers: expect.objectContaining({ Authorization: "Bearer session-token" }),
        body: JSON.stringify({ body: "A revised message" }),
      }),
    );
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });
});
