import { describe, expect, it } from "vitest";

import { DESTINATIONS, PACKAGES, destinationBySlug, packageBySlug } from "@/lib/content";

describe("placeholder content", () => {
  it("has unique destination slugs", () => {
    const slugs = DESTINATIONS.map((item) => item.slug);
    expect(new Set(slugs).size).toBe(slugs.length);
  });

  it("links every package to a real destination", () => {
    for (const item of PACKAGES) {
      expect(destinationBySlug(item.destinationSlug)).toBeDefined();
    }
  });

  it("shows no numeric price", () => {
    for (const item of PACKAGES) {
      expect(item).not.toHaveProperty("priceFromPaise");
      expect(item.priceNote.toLowerCase()).toContain("price on request");
    }
  });

  it("resolves lookups and rejects unknown slugs", () => {
    expect(destinationBySlug(DESTINATIONS[0].slug)?.name).toBe(DESTINATIONS[0].name);
    expect(destinationBySlug("nope")).toBeUndefined();
    expect(packageBySlug(PACKAGES[0].slug)?.title).toBe(PACKAGES[0].title);
    expect(packageBySlug("nope")).toBeUndefined();
  });
});
