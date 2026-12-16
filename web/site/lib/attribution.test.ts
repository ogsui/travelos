import { describe, expect, it } from "vitest";

import {
  ATTRIBUTION_STORAGE_KEY,
  attributionFromSearch,
  captureAttribution,
  readAttribution,
} from "@/lib/attribution";

function memoryStorage(initial: Record<string, string> = {}) {
  const data = new Map(Object.entries(initial));
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => {
      data.set(key, value);
    },
  };
}

describe("site attribution capture", () => {
  it("reads UTM, campaign and referral fields from the landing URL", () => {
    const result = attributionFromSearch(
      "?utm_source=google&utm_medium=cpc&utm_campaign=summer&utm_term=family+holiday&utm_content=banner-a&referral_code=FRIEND-20",
      "https://partner.example.test/landing?email=alice@example.test",
    );

    expect(result).toEqual({
      utm_source: "google",
      utm_medium: "cpc",
      utm_campaign: "summer",
      utm_term: "family holiday",
      utm_content: "banner-a",
      referrer: "https://partner.example.test",
      referral_code: "FRIEND-20",
    });
  });

  it("keeps only the referrer origin and drops invalid values", () => {
    const result = attributionFromSearch(
      "?utm_source=%20%20&utm_medium=abc%0Adef&utm_campaign=" + "x".repeat(201),
      "javascript:alert(1)",
    );

    expect(result.utm_source).toBeNull();
    expect(result.utm_medium).toBeNull();
    expect(result.utm_campaign).toBeNull();
    expect(result.referrer).toBeNull();
  });

  it("captures once per session and reads back the landing values", () => {
    const storage = memoryStorage();
    captureAttribution(storage, "?utm_source=first", "https://a.example.test/");
    captureAttribution(storage, "?utm_source=second", "https://b.example.test/");

    expect(readAttribution(storage)).toMatchObject({
      utm_source: "first",
      referrer: "https://a.example.test",
    });
    expect(storage.getItem(ATTRIBUTION_STORAGE_KEY)).toContain("first");
  });

  it("ignores a corrupt stored value", () => {
    expect(readAttribution(memoryStorage({ [ATTRIBUTION_STORAGE_KEY]: "not-json" }))).toBeNull();
  });
});
