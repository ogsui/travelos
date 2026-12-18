# Public site

The public website, destination guides, landing pages and inquiry form are
built in tasks 029 and 030. Kept as a separate app from the staff dashboard so
the public surface can be cached, indexed and deployed independently.

## Current (029–030)

Placeholder shell plus a visitor-initiated enquiry form. Synthetic copy, brand
and destinations are marked `TODO(owner)`; nothing is approved for publishing
(A1 gate). No analytics provider is bundled.

- `app/` — home, `/destinations`, `/destinations/[slug]`, `/packages`,
  `/packages/[slug]`, `/inquiry`, `/privacy`, plus `sitemap.xml` and `robots.txt`.
- `lib/content.ts` — synthetic destinations/packages. No numeric price: a package
  says "Price on request" until a verified, unexpired quote snapshot backs it.
- `lib/site.ts` — `SITE_URL` (falls back to a local origin), `WHATSAPP_NUMBER`
  (unset renders a configuration note) and server-only `API_BASE_URL` (unset
  disables the form).
- `lib/attribution.ts` + `components/attribution-capture.tsx` — first landing
  UTM/referrer/referral code captured once per session and forwarded by the form.
- `lib/consent.ts` / `lib/analytics.ts` — consent stored locally; `track()`
  drops every event unless consent is `granted` (no-op sink, no provider).
- `components/inquiry-form.tsx` — posts to the existing public
  `POST /channels/web-form` endpoint; submission grants no marketing consent.
- `lib/seo-pages.ts` + `app/content/[slug]/page.tsx` — render only A1-approved,
  sourced pages from `GET /seo/pages`, with JSON-LD and sitemap entries. An
  unreachable or unconfigured API yields no pages, never invented content.

## Commands

```
npm run dev       # http://localhost:3200
npm run lint
npm run typecheck
npm run test      # Vitest
npm run build
npm run e2e       # Playwright mobile + desktop + axe
npm run lighthouse  # built site, 90-point perf/a11y/SEO budget (desktop preset)
```

From the repo root: `make site-check`, `make site-e2e`, `make site-lighthouse`.
