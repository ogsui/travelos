import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { InquiryForm } from "@/components/inquiry-form";
import { ATTRIBUTION_STORAGE_KEY } from "@/lib/attribution";

const API = "http://api.test";

describe("InquiryForm", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.sessionStorage.clear();
    vi.restoreAllMocks();
  });

  it("does not offer submission when the API is unconfigured", () => {
    render(<InquiryForm apiBaseUrl={null} />);

    expect(screen.getByText(/not configured/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send enquiry" })).not.toBeInTheDocument();
  });

  it("requires a contact route and a message", async () => {
    const user = userEvent.setup();
    render(<InquiryForm apiBaseUrl={API} />);

    await user.type(screen.getByLabelText("Name"), "Taylor Example");
    await user.type(screen.getByLabelText("Message"), "Please help plan a synthetic trip.");
    await user.click(screen.getByRole("button", { name: "Send enquiry" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("email or phone");
    expect(screen.queryByText("Enquiry received")).not.toBeInTheDocument();
  });

  it("posts a bounded payload with the captured attribution", async () => {
    window.sessionStorage.setItem(
      ATTRIBUTION_STORAGE_KEY,
      JSON.stringify({
        utm_source: "google",
        utm_medium: "cpc",
        utm_campaign: "summer",
        utm_term: null,
        utm_content: null,
        referrer: "https://partner.example.test",
        referral_code: "FRIEND-20",
      }),
    );
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 202 });
    vi.stubGlobal("fetch", fetchMock);
    Object.defineProperty(globalThis.crypto, "randomUUID", {
      configurable: true,
      value: () => "11111111-1111-7111-8111-111111111111",
    });

    const user = userEvent.setup();
    render(<InquiryForm apiBaseUrl={API} />);
    await user.type(screen.getByLabelText("Name"), "Taylor Example");
    await user.type(screen.getByLabelText("Email"), "taylor@example.test");
    await user.type(screen.getByLabelText("Message"), "Please help plan a synthetic trip.");
    await user.click(screen.getByRole("button", { name: "Send enquiry" }));

    expect(await screen.findByText("Enquiry received")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(`${API}/channels/web-form`);
    expect(init.method).toBe("POST");
    const body = JSON.parse(init.body as string) as Record<string, unknown>;
    expect(body).toMatchObject({
      submission_id: "11111111-1111-7111-8111-111111111111",
      email: "taylor@example.test",
      message: "Please help plan a synthetic trip.",
      utm_source: "google",
      utm_campaign: "summer",
      referrer: "https://partner.example.test",
      referral_code: "FRIEND-20",
    });
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
  });
});
