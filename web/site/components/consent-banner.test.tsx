import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import { ConsentBanner } from "@/components/consent-banner";
import { CONSENT_STORAGE_KEY, readConsent } from "@/lib/consent";

describe("ConsentBanner", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("shows before a choice and records a rejection", async () => {
    const user = userEvent.setup();
    render(<ConsentBanner />);

    const region = await screen.findByRole("region", { name: "Cookie and analytics consent" });
    expect(region).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Reject analytics" }));

    await waitFor(() => expect(screen.queryByRole("region")).not.toBeInTheDocument());
    expect(window.localStorage.getItem(CONSENT_STORAGE_KEY)).toBe("denied");
    expect(readConsent(window.localStorage)).toBe("denied");
  });

  it("records acceptance", async () => {
    const user = userEvent.setup();
    render(<ConsentBanner />);

    await screen.findByRole("region", { name: "Cookie and analytics consent" });
    await user.click(screen.getByRole("button", { name: "Accept analytics" }));

    expect(window.localStorage.getItem(CONSENT_STORAGE_KEY)).toBe("granted");
  });

  it("stays hidden when a choice already exists", () => {
    window.localStorage.setItem(CONSENT_STORAGE_KEY, "denied");
    render(<ConsentBanner />);
    expect(screen.queryByRole("region")).not.toBeInTheDocument();
  });
});
