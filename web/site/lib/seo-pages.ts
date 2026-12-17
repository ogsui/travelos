/**
 * Published SEO pages from the public read endpoint.
 *
 * Build-time fetch is best-effort: an unreachable or unconfigured API yields no
 * pages, so the site still builds. Only reviewed, A1-approved pages are returned
 * by the backend.
 */

import { apiBaseUrl } from "@/lib/site";

export type PublishedPage = {
  slug: string;
  kind: string;
  title: string;
  body: string;
  sources: string[];
  updated_at: string;
};

function isPublishedPage(value: unknown): value is PublishedPage {
  if (typeof value !== "object" || value === null) {
    return false;
  }
  const item = value as Record<string, unknown>;
  return (
    typeof item.slug === "string" &&
    typeof item.kind === "string" &&
    typeof item.title === "string" &&
    typeof item.body === "string" &&
    Array.isArray(item.sources) &&
    item.sources.every((source) => typeof source === "string") &&
    typeof item.updated_at === "string"
  );
}

export async function publishedPages(): Promise<PublishedPage[]> {
  const base = apiBaseUrl();
  if (base === null) {
    return [];
  }
  try {
    const response = await fetch(`${base}/seo/pages`, {
      signal: AbortSignal.timeout(3_000),
    });
    if (!response.ok) {
      return [];
    }
    const data: unknown = await response.json();
    return Array.isArray(data) ? data.filter(isPublishedPage) : [];
  } catch {
    return [];
  }
}
