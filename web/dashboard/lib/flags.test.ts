import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { loadFlags, setFlag, toFlag } from "@/lib/flags";

function response(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  } as unknown as Response;
}

describe("flag view model", () => {
  it("marks an operator-held switch as read-only", () => {
    expect(
      toFlag({ key: "email", enabled: false, source: "operator_kill_switch", scope: "global" }),
    ).toEqual({
      key: "email",
      enabled: false,
      editable: false,
      note: "Held off by the deployment's operator switch; it cannot be enabled here.",
    });
  });

  it("explains default-off and stored decisions", () => {
    expect(toFlag({ key: "sms", enabled: false, source: "default", scope: "global" }).note).toContain(
      "No owner decision",
    );
    expect(
      toFlag({ key: "whatsapp", enabled: true, source: "database", scope: "global" }),
    ).toMatchObject({ editable: true, enabled: true });
  });
});

describe("flag API", () => {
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

  it("loads flags with a bearer token", async () => {
    fetchMock.mockResolvedValueOnce(
      response([{ key: "email", enabled: false, source: "default", scope: "global" }]),
    );

    const flags = await loadFlags("session-token");

    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/admin/flags",
      expect.objectContaining({ headers: { Accept: "application/json", Authorization: "Bearer session-token" } }),
    );
    expect(flags[0].key).toBe("email");
  });

  it("fails closed when the API refuses the list", async () => {
    fetchMock.mockResolvedValueOnce(response({ error: "permission_denied" }, 403));
    await expect(loadFlags("session-token")).rejects.toMatchObject({ status: 403 });
  });

  it("puts the new switch value", async () => {
    fetchMock.mockResolvedValueOnce(response({}));

    await setFlag("session-token", "email", true);

    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/admin/flags/email",
      expect.objectContaining({
        method: "PUT",
        headers: expect.objectContaining({ Authorization: "Bearer session-token" }),
        body: JSON.stringify({ enabled: true }),
      }),
    );
  });
});
