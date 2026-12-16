/**
 * Synthetic placeholder destinations and packages.
 *
 * Names and copy are deliberately obvious placeholders. No numeric price is
 * shown: a public price may only come from a verified, unexpired quote snapshot
 * (task 027 rule), which does not exist yet. `TODO(owner)` marks the copy and
 * pricing work that must happen before launch.
 */

export type Destination = {
  slug: string;
  name: string;
  region: string;
  summary: string;
  highlights: readonly string[];
};

export type TravelPackage = {
  slug: string;
  destinationSlug: string;
  title: string;
  nights: number;
  summary: string;
  includes: readonly string[];
  priceNote: string;
};

export { PLACEHOLDER_NOTE } from "@/lib/site";

export const PLACEHOLDER_PRICING_NOTE = "Price on request — confirmed after a verified quote.";

export const DESTINATIONS: readonly Destination[] = [
  {
    slug: "placeholder-beach",
    name: "Placeholder Beach",
    region: "Sample Coast",
    summary:
      "Synthetic destination copy for a beach holiday. Replace with owner-approved copy and licensed photos.",
    highlights: ["Sample shoreline walk", "Sample family activities", "Sample local cuisine"],
  },
  {
    slug: "placeholder-hills",
    name: "Placeholder Hills",
    region: "Sample Highlands",
    summary:
      "Synthetic destination copy for a hill retreat. Replace with owner-approved copy and licensed photos.",
    highlights: ["Sample viewpoint", "Sample nature trail", "Sample heritage stay"],
  },
  {
    slug: "placeholder-heritage",
    name: "Placeholder Heritage",
    region: "Sample Old City",
    summary:
      "Synthetic destination copy for a heritage break. Replace with owner-approved copy and licensed photos.",
    highlights: ["Sample guided walk", "Sample museum visit", "Sample craft market"],
  },
];

export const PACKAGES: readonly TravelPackage[] = [
  {
    slug: "placeholder-beach-4n",
    destinationSlug: "placeholder-beach",
    title: "Placeholder Beach 4-night family break",
    nights: 4,
    summary:
      "Synthetic package copy. Itinerary, inclusions and dates are placeholders pending owner-approved content.",
    includes: ["Sample stay", "Sample transfers", "Sample breakfast"],
    priceNote: PLACEHOLDER_PRICING_NOTE,
  },
  {
    slug: "placeholder-hills-3n",
    destinationSlug: "placeholder-hills",
    title: "Placeholder Hills 3-night retreat",
    nights: 3,
    summary:
      "Synthetic package copy. Itinerary, inclusions and dates are placeholders pending owner-approved content.",
    includes: ["Sample stay", "Sample guided trail", "Sample breakfast"],
    priceNote: PLACEHOLDER_PRICING_NOTE,
  },
];

export function destinationBySlug(slug: string): Destination | undefined {
  return DESTINATIONS.find((item) => item.slug === slug);
}

export function packageBySlug(slug: string): TravelPackage | undefined {
  return PACKAGES.find((item) => item.slug === slug);
}

export function packagesForDestination(slug: string): readonly TravelPackage[] {
  return PACKAGES.filter((item) => item.destinationSlug === slug);
}
