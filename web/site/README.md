# Public site

The public website, destination guides, landing pages and inquiry form are
built in tasks 029 and 030. Kept as a separate app from the staff dashboard so
the public surface can be cached, indexed and deployed independently.

## 029a (current)

Placeholder shell only — synthetic copy, brand and destinations marked
`TODO(owner)`; nothing is approved for publishing (A1 gate). No backend call and
no analytics script.

- `app/` — home, `/destinations`, `/destinations/[slug]`, `/packages`,
  `/packages/[slug]`, `/privacy`, plus `sitemap.xml` and `robots.txt`.
- `lib/content.ts` — synthetic destinations/packages. No numeric price: a package
  says "Price on request" until a verified, unexpired quote snapshot backs it.
- `lib/site.ts` — `SITE_URL` (falls back to a local origin) and
  `WHATSAPP_NUMBER` (unset renders a configuration note rather than a number).
- `lib/consent.ts` / `lib/analytics.ts` — consent stored locally; `track()`
  drops every event unless consent is `granted` (no-op sink, no provider).
- `components/` — consent banner and WhatsApp click-to-chat link.

## Commands

```
npm run dev       # http://localhost:3200
npm run lint
npm run typecheck
npm run test      # Vitest
npm run build
npm run e2e       # Playwright mobile + desktop + axe
```

From the repo root: `make site-check` and `make site-e2e`.
