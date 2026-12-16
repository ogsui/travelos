import { describe, expect, it } from "vitest";

import { CONSENT_STORAGE_KEY, readConsent, writeConsent } from "@/lib/consent";

function memoryStorage(initial: Record<string, string> = {}) {
  const data = new Map(Object.entries(initial));
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => {
      data.set(key, value);
    },
  };
}

describe("consent storage", () => {
  it("returns null before a choice is made", () => {
    expect(readConsent(memoryStorage())).toBeNull();
  });

  it("round-trips a granted choice", () => {
    const storage = memoryStorage();
    writeConsent(storage, "granted");
    expect(storage.getItem(CONSENT_STORAGE_KEY)).toBe("granted");
    expect(readConsent(storage)).toBe("granted");
  });

  it("ignores an unrecognised stored value", () => {
    expect(readConsent(memoryStorage({ [CONSENT_STORAGE_KEY]: "maybe" }))).toBeNull();
  });
});
