/**
 * Consent-state helpers for the public site.
 *
 * Storage is passed in so the functions are pure and testable without a DOM.
 * Nothing is written until the visitor makes a choice.
 */

export const CONSENT_STORAGE_KEY = "travelos.site.consent.v1";

export type ConsentChoice = "granted" | "denied";

type ReadableStorage = Pick<Storage, "getItem">;
type WritableStorage = Pick<Storage, "setItem">;

export function readConsent(storage: ReadableStorage): ConsentChoice | null {
  const raw = storage.getItem(CONSENT_STORAGE_KEY);
  return raw === "granted" || raw === "denied" ? raw : null;
}

export function writeConsent(storage: WritableStorage, choice: ConsentChoice): void {
  storage.setItem(CONSENT_STORAGE_KEY, choice);
}
