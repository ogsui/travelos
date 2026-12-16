import { describe, expect, it, vi } from "vitest";

import { track } from "@/lib/analytics";
import { CONSENT_STORAGE_KEY } from "@/lib/consent";

function storageWith(value: string | null) {
  return {
    getItem: (key: string) => (key === CONSENT_STORAGE_KEY ? value : null),
  };
}

describe("consent-gated analytics", () => {
  it("emits nothing before a choice is made", () => {
    const sink = vi.fn();
    expect(track({ name: "page_view" }, { storage: storageWith(null), sink })).toBe(false);
    expect(sink).not.toHaveBeenCalled();
  });

  it("emits nothing when consent is denied", () => {
    const sink = vi.fn();
    expect(track({ name: "page_view" }, { storage: storageWith("denied"), sink })).toBe(false);
    expect(sink).not.toHaveBeenCalled();
  });

  it("emits only after consent is granted", () => {
    const sink = vi.fn();
    const event = { name: "cta_click", props: { target: "whatsapp" } };
    expect(track(event, { storage: storageWith("granted"), sink })).toBe(true);
    expect(sink).toHaveBeenCalledWith(event);
  });

  it("fails closed when there is no storage", () => {
    const sink = vi.fn();
    expect(track({ name: "page_view" }, { sink })).toBe(false);
    expect(sink).not.toHaveBeenCalled();
  });
});
