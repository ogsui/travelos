"use client";

import { useSyncExternalStore } from "react";

import { CONSENT_STORAGE_KEY, writeConsent, type ConsentChoice } from "@/lib/consent";

const CONSENT_EVENT = "travelos:consent-change";

function subscribe(onChange: () => void): () => void {
  window.addEventListener("storage", onChange);
  window.addEventListener(CONSENT_EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(CONSENT_EVENT, onChange);
  };
}

type ConsentSnapshot = ConsentChoice | "unknown" | null;

function getSnapshot(): ConsentSnapshot {
  try {
    const raw = window.localStorage.getItem(CONSENT_STORAGE_KEY);
    return raw === "granted" || raw === "denied" ? raw : null;
  } catch {
    return null;
  }
}

// Hide until hydration so a returning visitor never sees the banner flash.
function getServerSnapshot(): ConsentSnapshot {
  return "unknown";
}

/**
 * Stores the visitor's analytics choice. It never emits an analytics event:
 * the gate lives in `lib/analytics.ts`, which refuses everything but "granted".
 */
export function ConsentBanner() {
  const choice = useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);

  if (choice !== null) {
    return null;
  }

  const decide = (next: ConsentChoice) => {
    writeConsent(window.localStorage, next);
    window.dispatchEvent(new Event(CONSENT_EVENT));
  };

  return (
    <section aria-label="Cookie and analytics consent" className="consent-banner" role="region">
      <p className="consent-copy">
        We use optional analytics only if you accept. Nothing is tracked before you choose. See the{" "}
        <a href="/privacy">privacy notice</a> for details.
      </p>
      <div className="consent-actions">
        <button className="button" onClick={() => decide("granted")} type="button">
          Accept analytics
        </button>
        <button className="button button-secondary" onClick={() => decide("denied")} type="button">
          Reject analytics
        </button>
      </div>
    </section>
  );
}
