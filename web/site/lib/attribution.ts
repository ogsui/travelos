/**
 * Landing attribution capture for the public site.
 *
 * Values are untrusted URL/browser data. Invalid or overlong values are dropped
 * rather than forwarded; a referrer is reduced to its origin so a query string
 * cannot carry a visitor's email or phone into a form submission.
 */

export type SiteAttribution = {
  utm_source: string | null;
  utm_medium: string | null;
  utm_campaign: string | null;
  utm_term: string | null;
  utm_content: string | null;
  referrer: string | null;
  referral_code: string | null;
};

export const ATTRIBUTION_STORAGE_KEY = "travelos.site.attribution.v1";

type ReadableStorage = Pick<Storage, "getItem">;
type WritableStorage = Pick<Storage, "getItem" | "setItem">;

const MAX_LENGTH = 200;
const REFERRAL_CODE = /^[A-Za-z0-9_-]+$/;

function clean(value: string | null, max = MAX_LENGTH): string | null {
  if (value === null) {
    return null;
  }
  const normalized = value.trim();
  if (!normalized || normalized.length > max || /[\u0000-\u001f\u007f]/.test(normalized)) {
    return null;
  }
  return normalized;
}

function referrerOrigin(value: string): string | null {
  if (!value) {
    return null;
  }
  try {
    const url = new URL(value);
    if (url.protocol !== "http:" && url.protocol !== "https:") {
      return null;
    }
    if (url.username || url.password) {
      return null;
    }
    return `${url.protocol}//${url.host}`;
  } catch {
    return null;
  }
}

export function attributionFromSearch(search: string, referrer: string): SiteAttribution {
  const params = new URLSearchParams(search);
  const code = clean(params.get("referral_code"), 64);
  return {
    utm_source: clean(params.get("utm_source")),
    utm_medium: clean(params.get("utm_medium")),
    utm_campaign: clean(params.get("utm_campaign")),
    utm_term: clean(params.get("utm_term")),
    utm_content: clean(params.get("utm_content")),
    referrer: referrerOrigin(referrer),
    referral_code: code !== null && REFERRAL_CODE.test(code) ? code : null,
  };
}

export function readAttribution(storage: ReadableStorage): SiteAttribution | null {
  try {
    const raw = storage.getItem(ATTRIBUTION_STORAGE_KEY);
    if (raw === null) {
      return null;
    }
    const parsed: unknown = JSON.parse(raw);
    if (typeof parsed !== "object" || parsed === null) {
      return null;
    }
    return parsed as SiteAttribution;
  } catch {
    return null;
  }
}

/** The first page view of a session wins; later navigation cannot overwrite it. */
export function captureAttribution(
  storage: WritableStorage,
  search: string,
  referrer: string,
): void {
  if (readAttribution(storage) !== null) {
    return;
  }
  try {
    storage.setItem(
      ATTRIBUTION_STORAGE_KEY,
      JSON.stringify(attributionFromSearch(search, referrer)),
    );
  } catch {
    // Storage may be disabled; the form simply posts without attribution.
  }
}
