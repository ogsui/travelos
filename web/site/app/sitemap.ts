import type { MetadataRoute } from "next";

import { DESTINATIONS, PACKAGES } from "@/lib/content";
import { siteUrl } from "@/lib/site";

export default function sitemap(): MetadataRoute.Sitemap {
  const base = siteUrl();
  const routes = [
    "",
    "/destinations",
    "/packages",
    "/inquiry",
    "/privacy",
    ...DESTINATIONS.map((destination) => `/destinations/${destination.slug}`),
    ...PACKAGES.map((item) => `/packages/${item.slug}`),
  ];

  return routes.map((route) => ({
    url: `${base}${route}`,
    changeFrequency: "weekly" as const,
    priority: route === "" ? 1 : 0.7,
  }));
}
