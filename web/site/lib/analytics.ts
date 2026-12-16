/**
 * Consent-gated analytics events.
 *
 * No event is emitted until the visitor has explicitly granted consent. The
 * default sink is a no-op: no third-party script or analytics ID is bundled.
 * A real provider can be wired later behind the same consent check.
 */

import { readConsent } from "@/lib/consent";

export type AnalyticsEvent = {
  name: string;
  props?: Record<string, string | number>;
};

export type EventSink = (event: AnalyticsEvent) => void;

type ReadableStorage = Pick<Storage, "getItem">;

const noopSink: EventSink = () => {
  // No analytics provider is configured. Events are dropped, not queued.
};

export function track(
  event: AnalyticsEvent,
  options: { storage?: ReadableStorage; sink?: EventSink } = {},
): boolean {
  const storage =
    options.storage ?? (typeof window !== "undefined" ? window.localStorage : undefined);
  if (storage === undefined || readConsent(storage) !== "granted") {
    return false;
  }
  (options.sink ?? noopSink)(event);
  return true;
}
