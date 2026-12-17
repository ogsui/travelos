import type { MetadataRoute } from "next";

import { DESTINATIONS, PACKAGES } from "@/lib/content";
import { publishedPages } from "@/lib/seo-pages";
import { siteUrl } from "@/lib/site";

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const base = siteUrl();
  const pages = await publishedPages();
  const routes = [
    "",
    "/destinations",
    "/packages",
    "/inquiry",
    "/privacy",
    ...DESTINATIONS.map((destination) => `/destinations/${destination.slug}`),
    ...PACKAGES.map((item) => `/packages/${item.slug}`),
    ...pages.map((page) => `/content/${page.slug}`),
  ];

  return routes.map((route) => ({
    url: `${base}${route}`,
    changeFrequency: "weekly" as const,
    priority: route === "" ? 1 : 0.7,
  }));
}
