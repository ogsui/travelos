import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { formatPaise, loadOperations } from "@/lib/operations";

function response(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  } as unknown as Response;
}

describe("operations loader", () => {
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

  it("loads bookings and invoices with the bearer token", async () => {
    fetchMock
      .mockResolvedValueOnce(response([{ id: "b1", state: "HELD" }]))
      .mockResolvedValueOnce(response([{ id: "i1", status: "issued" }]));

    const data = await loadOperations("session-token");

    expect(data).toEqual({
      bookings: [{ id: "b1", state: "HELD" }],
      invoices: [{ id: "i1", status: "issued" }],
      bookingsDenied: false,
      invoicesDenied: false,
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/bookings",
      expect.objectContaining({ headers: { Accept: "application/json", Authorization: "Bearer session-token" } }),
    );
    expect(fetchMock).toHaveBeenCalledWith(
      "https://api.example.test/billing/invoices",
      expect.objectContaining({ headers: { Accept: "application/json", Authorization: "Bearer session-token" } }),
    );
  });

  it("degrades to the permitted list when one endpoint denies the role", async () => {
    fetchMock
      .mockResolvedValueOnce(response({ error: "permission_denied" }, 403))
      .mockResolvedValueOnce(response([{ id: "i1" }]));

    expect(await loadOperations("session-token")).toEqual({
      bookings: [],
      invoices: [{ id: "i1" }],
      bookingsDenied: true,
      invoicesDenied: false,
    });
  });

  it("fails closed when both endpoints deny the role or the API is down", async () => {
    fetchMock.mockResolvedValue(response({ error: "permission_denied" }, 403));
    await expect(loadOperations("session-token")).rejects.toMatchObject({ status: 403 });

    fetchMock.mockResolvedValue(response({ error: "api_unavailable" }, 0));
    await expect(loadOperations("session-token")).rejects.toMatchObject({ code: "api_unavailable" });
  });
});

describe("formatPaise", () => {
  it("formats exact integer paise without floating point", () => {
    expect(formatPaise(1_084_000, "INR")).toBe("INR 10,840.00");
    expect(formatPaise(5, "INR")).toBe("INR 0.05");
    expect(formatPaise(0, "USD")).toBe("USD 0.00");
    expect(formatPaise(123_456_789, "INR")).toBe("INR 1,234,567.89");
  });
});
