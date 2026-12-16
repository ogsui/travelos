/**
 * Public-site configuration.
 *
 * Everything brand- or owner-specific is a placeholder until the owner supplies
 * a domain, logo and approved copy. Nothing here is a real price, claim or link.
 */

export const SITE_NAME = "TravelOS Holidays (placeholder)";

export const SITE_DESCRIPTION =
  "Synthetic placeholder public site for the travel agency. Replace this copy with owner-approved text before launch.";

export const PLACEHOLDER_NOTE =
  "Placeholder content for the public site. Replace with owner-approved copy and licensed imagery before publishing.";

/** The owner has not supplied a domain yet; fall back to a local URL. */
export function siteUrl(): string {
  const raw = (process.env.SITE_URL ?? "").trim();
  return raw.length > 0 ? raw.replace(/\/+$/, "") : "http://localhost:3200";
}

/**
 * Server-only API origin for the public inquiry form. Unset disables the form;
 * the site never invents an API location.
 */
export function apiBaseUrl(): string | null {
  const raw = (process.env.API_BASE_URL ?? "").trim();
  return raw.length > 0 ? raw.replace(/\/+$/, "") : null;
}

/**
 * WhatsApp click-to-chat number in international format (digits only).
 *
 * Returns null when unset so the site shows a configuration note rather than
 * inventing a number. Click-to-chat is user-initiated: the system never sends a
 * message on its own.
 */
export function whatsappNumber(): string | null {
  const raw = (process.env.WHATSAPP_NUMBER ?? "").trim();
  if (raw.length === 0) {
    return null;
  }
  return raw.replace(/[^0-9]/g, "") || null;
}

export function whatsappHref(message: string): string | null {
  const number = whatsappNumber();
  if (number === null) {
    return null;
  }
  const query = message.trim().length > 0 ? `?text=${encodeURIComponent(message.trim())}` : "";
  return `https://wa.me/${number}${query}`;
}
