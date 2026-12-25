# Dashboard

Next.js (App Router, TypeScript strict) staff dashboard. Task 017 provides the
shell, sign-in, approval queue/review, inbox with edit-in-place, the owner
kill-switch panel at `/controls`, axe checks and the full
approve/edit/reject/escalate browser suite. Later slices add the read-only
`/ads` view of campaigns and offline conversions (031b), the `/analytics`
overview (033), where margin figures are removed by the API for non-finance
roles, `/shadow` (039), the `MODE=shadow`-only 30-day shadow run, and `/pilot` (040), the live go-live readiness and first-two-weeks monitoring view. All data
comes from the server-side API client; the browser only holds an
httpOnly session cookie.

## Local commands

```sh
npm install
npm run dev        # http://localhost:3000
npm run lint
npm run test       # Vitest + Testing Library
npm run typecheck
npm run build
npx playwright install chromium   # once per machine
npm run e2e        # starts its own dev server on :3100
npm run e2e:flows  # full workflows against the mock API on :3103/:3200
```

`make web-check` runs lint + unit tests + typecheck + build; `make web-e2e` runs
the fail-closed browser suite and `make web-e2e-flows` the full workflow suite. The Playwright config uses port 3100 so a dev server already
running on 3000 is never mistaken for the app under test.

## Configuration

| Variable | Purpose |
|---|---|
| `API_BASE_URL` | Server-side API origin (e.g. `http://api:8000` in compose). Required in production; development falls back to `http://localhost:8000`. |
| `MODE` | `test` / `shadow` / `live`; shown as the header badge. Defaults to `test`. |
| `SESSION_COOKIE_SECURE` | `false` only for a local plain-http stack. Cookies are `secure` in production otherwise. |

The browser never receives an API token or the API origin. `POST /auth/login`
runs in a server action, and the returned access token is stored in the httpOnly
`travelos_dashboard_session` cookie; every API call is made by the Next.js server
with `Authorization: Bearer`. There is no `NEXT_PUBLIC_` API setting.

Fail-closed behaviour: with no `API_BASE_URL` in production the dashboard calls
no API (`api_not_configured`), and if the API is unreachable it shows an
"API unavailable" screen rather than an empty shell. Sending nothing is always
better than showing stale approvals.

## Rules

- Mobile-first. Approvals are done from phones.
- Server-side authorization on every request, not just hidden buttons.
- No secrets in client bundles or client components.
- No real customer data in development. Use `MODE=test` and synthetic data.
- `/ads` is read-only: campaigns need A1 approval and budget increases stay owner-only; no browser control calls an ad platform.
- `/shadow` works only when the API runs with `MODE=shadow`; it shows an explicit fail-closed state for `403`, `shadow_mode_required` or an API outage rather than an empty run. Owner/admin/agent can copy inquiries, record staff feedback and generate weekly reports; only the owner can sign the append-only go/no-go decision, and `go` is disabled until every checklist gate passes. No browser control sends anything to a customer or supplier.
- `/operations` is a read-only view of stored bookings (`GET /bookings`) and invoices (`GET /billing/invoices`); roles see only the list they may read, and no button can book, ticket, pay, issue or void anything.
- `/pilot` shows the live go-live checklist, LOCKED action verification, staged channel plan and 14-day recorded counts; `incident_free` is never claimed automatically. Only the owner can sign go-live evidence or record a channel stage, and recording a stage never enables a kill switch or sends anything.
