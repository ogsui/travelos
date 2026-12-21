# 02 Architecture

## Style
Modular monolith, hexagonal (ports & adapters). Domain logic is pure Python. Every external system sits behind an interface with a mock. Modules talk through service calls and domain events (transactional outbox). One API, background workers, one dashboard, one public site.

## Runtime components
```
Channels: WhatsApp | Email | Web form | IG/FB DM | GBP | Phone log
        | webhooks
        v
   API (FastAPI) <----> Dashboard (Next.js: approvals, inbox, CRM, analytics)
        |   \
        |    +--> PostgreSQL (system of record)   Redis (queues, cache, locks)
        |    +--> Object store (PDFs, media)
        v
   Workers (Celery): workflows, supplier calls, LLM jobs, rendering, campaigns
   Beat: timers (expiry, reminders, schedules, nightly jobs)
   Portal price worker (Playwright): isolated container, owner-authorized accounts only
        |
   LLM Gateway --> providers (policy-gated by data class)
```

## Stack
Python 3.12, FastAPI (sync endpoints), SQLAlchemy 2 + Alembic, PostgreSQL 16, Redis, Celery + beat, Pydantic v2, httpx, tenacity, WeasyPrint, Playwright, openpyxl, Next.js + TypeScript (dashboard + public site), MinIO/S3, Docker Compose. Observability: structured JSON logs, Prometheus metrics, Sentry-compatible error reporting.

## Module map (`src/travelos/`)
| Module | Responsibility |
|---|---|
| core | settings, modes, flags, audit, money, ids, time, errors, idempotency, outbox |
| security | auth, RBAC, encryption, redaction |
| workflow | state machines, timers, jobs |
| approvals | action policies, approval requests, graduation tracking |
| llm | gateway, prompt registry, redaction, evals |
| crm | customers, travellers, consent, segments, import | adds deterministic RFM/lead scoring from booked and stated facts only, explainable segment labels, consent-filtered marketing audiences and reactivation lists (task 025) |
| channels | whatsapp, email, sms, instagram, facebook, gbp, webform, mock |
| inquiry | requirement schema, parser, missing-info logic |
| conversation | sales/support drafting, handoff rules, follow-up cadences |
| suppliers | normalized models, simulator, registry, parallel search, snapshots, authorized portal adapters |
| packages | deterministic itinerary builder, occupancy/age rules, persisted itineraries, option tiers |
| market | competitor comparability, reference price, adapters, append-only snapshot history and the per-site collection loop (portals pending 014b) |
| pricing | rule loading with placeholder detection (`NEEDS_CONFIG`); exact FX/rounding/margin/tax primitives; deterministic quote assembly with statuses and explanations; trusted competitor ceiling from stored snapshots; append-only persistence of approved rule sets, tax tables, FX observations and calculations; owner-only routing for below-floor and uncompetitive prices |
| quotes | quote/revision persistence with exact integer-paise lines copied from a stored calculation, append-only revisions/lines, revision diffs and the acceptance window (016a); staff-labelled, append-only multi-option groups with no invented tier ranking (016b1); fail-closed owner presentation rules and pure HTML rendering that shows the total and only tax lines (016b2a); a DB document builder over one quote or a staff-labelled group, lazy WeasyPrint PDF output that is never persisted, and a `quote.rendered` audit (016b2b); hashed accept links and an append-only view/accept timeline (016c1); a two-step send pipeline that opens a `quote.send` approval and then re-checks consent, the channel kill switch and the runtime mode before handing the rendered document to a transport (016c2a); public token-only link endpoints for status, the rendered document and acceptance, guarded by a per-source abuse limit (016c2b); an append-only owner price override that authorises a below-floor or uncompetitive calculation at a deterministic owner total (016c2c1), its owner-only endpoint (016c2c2) and follow-ups (016d) |
| payments | gateway adapter, schedules, reconciliation | mock-only: integer-paise instalments, approval-gated hosted links, HMAC-signed idempotent webhooks, daily reconciliation/reminder human tasks and human-recorded refunds; real gateway and approved reminder templates are `TODO(owner)` |
| booking | revalidation, booking orchestration, references | mock-only: API with LOCKED human confirmation, partial-failure escalation, human-supplied ticket/voucher refs and human-recorded supplier funding; real supplier rules and adapter are `TODO(owner)` |
| billing | invoices, ledger, exports, tax tables | mock-only: append-only ledger, row-locked gapless numbering, invoices with accountant issue, void/credit-note flow and fixture PDF; real formats/series/tax tables/A0 filing are `NEEDS_CONFIG`/`TODO(owner)` |
| documents | itinerary/voucher bundles, portal, checks | mock-only: consistency-checked bundles, hash-only expiring portal links, fixture PDF with "To be confirmed" visa section and documents.send approval requests; no sending, weather/FX/visa sources are `TODO(owner)` |
| support | KB, intents, change/cancel workflows, disruption | mock-only: approved KB grounding, human-only requests, urgent disruption and complaint incidents, approval-gated reply drafts; no sends, real KB/contacts are `TODO(owner)` |
| postsales | feedback, reviews, referrals, occasion messages | mock-only: consent-required testimonials behind LOCKED publish approval, feedback/review requests behind A2 approval, referral rewards with approvals, occasion drafts with consent/cap/window checks; no sends or payouts; review link and reward policy are `TODO(owner)` |
| outreach | campaigns, audiences, templates, caps | mock-only: consent-filtered audiences, LOCKED audience approval, deterministic A/B, caps/windows, auto-pause, global STOP and cold outreach LOCKED OFF by DB constraint; no sends |
| marketing | content engine, social publishing, ads, seo | mock-only: ideas/calendar, unexpired-snapshot price verification, licensed assets, AI-image labels, human-written variants with per-draft approvals, brand-voice lint requiring owner samples and deterministic video scripts; no publishing |
| social | publishing adapters, scheduling, metrics, triage | mock-only: PublishAdapter + Mock with per-account kill switches (OFF by default), token-expiry gates, approved-draft-only idempotent scheduling, idempotent metric ingestion, deterministic comment/DM triage (complaints escalate to a human task) and approval-gated replies via `social.reply`; token values never stored (secret-store pointer only); no platform API calls and nothing is sent |
| analytics | marts, dashboards, digests |
| orchestrator | manager: SLAs, routing, graduation, digests |
| admin | config screens, seed, diagnostics |

Layering inside each module: `domain/` (pure) -> `services/` -> `adapters/` -> `api/`. Domain never imports adapters.

## Core flow: inquiry to invoice
1. Message arrives on a channel adapter -> normalized into tenant-scoped `Conversation` and encrypted `Message` records -> consent/identity matched -> `Inquiry` created (RECEIVED). CRM timeline reads normalized messages newest first.
2. Acknowledgement from approved template (A3 once enabled).
3. Parser builds a `Requirement`; missing fields -> NEEDS_INFO with clarifying questions (approval per matrix).
4. Supplier searches (parallel, with timeouts) -> immutable snapshots. Competitor snapshots fetched if enabled.
5. Package builder -> option tiers. Pricing engine -> floor/recommended/ceiling + explanation.
6. Quote draft + PDF -> PENDING_APPROVAL. Human reviews diff-style screen -> approves/edits/rejects.
7. Quote sent; follow-up cadence starts. Customer accepts -> payment link/schedule.
8. Payment recorded by webhook; human verifies and funds the supplier (human-only).
9. Booking orchestrator: revalidate fare -> human confirms -> idempotent booking -> store references.
10. Billing: invoice + receipt + voucher drafts -> accountant approval (per matrix) -> ledger -> master Excel updated.
11. Documents delivered; support agent active; post-trip sequence scheduled.

## State machines (authoritative; implemented in task 004)
- **Inquiry**: RECEIVED -> PARSED -> NEEDS_INFO <-> PARSED -> SEARCHING -> PRICED -> PENDING_APPROVAL -> APPROVED -> QUOTE_SENT -> NEGOTIATING -> ACCEPTED -> AWAITING_PAYMENT -> PAID -> BOOKING -> BOOKED -> INVOICED -> DOCS_SENT -> TRAVELLING -> COMPLETED -> CLOSED. Exits: REJECTED, EXPIRED, LOST, CANCELLED.
- **Quote**: DRAFT -> PENDING_APPROVAL -> APPROVED -> SENT -> VIEWED -> ACCEPTED | EXPIRED | REVISED (new revision) | REJECTED.
- **Booking**: PENDING_CONFIRMATION (human) -> REVALIDATING -> HELD -> TICKETING -> CONFIRMED | FAILED_PARTIAL -> NEEDS_HUMAN; CONFIRMED -> CANCEL_REQUESTED -> CANCELLED.
- **Payment**: LINK_CREATED -> PARTIAL -> PAID | FAILED | EXPIRED; PAID -> REFUND_REQUESTED -> REFUNDED (recorded by a human).
- **Campaign**: DRAFT -> AUDIENCE_PENDING -> CONTENT_PENDING -> SCHEDULED -> RUNNING -> PAUSED | COMPLETED.
- **ContentItem**: IDEA -> DRAFT -> PENDING_APPROVAL -> SCHEDULED -> PUBLISHED -> ANALYZED | REJECTED.

Implementation note (task 004): the definitions live in `workflow/definitions.py` as immutable data. `TICKETING -> FAILED_PARTIAL -> NEEDS_HUMAN` is the escalation path. Campaign additionally allows `PAUSED -> RUNNING` (`resume`) so an operator can recover a paused campaign; this is the only edge beyond the list above. Transition effects are event-type names written to the transactional outbox. Guards use fail-closed booleans (`approved`, `human_confirmed`, `audience_approved`, `content_approved`); a missing or non-`True` value rejects the transition.

## LLM architecture
All model calls go through `llm/gateway`:
- Providers: Fake (tests), OpenAI-compatible (covers OpenCode Zen, OpenRouter, local servers, and other compatible endpoints), Anthropic. Each has policy flags: `no_training`, `synthetic_only`.
- Data classes: `synthetic | customer | public`. A call with `customer` or `public` data requires a provider with `no_training=True` and `synthetic_only=False`; an ineligible call is blocked before any network request. A caller may escalate a prompt's declared class but never downgrade it.
- Placeholders replace PII before the call; the mapping stays in process memory and is restored in the answer. Stored requests/responses keep placeholders.
- Outputs are validated against the JSON Schema declared by the prompt; one repair retry; then the next provider, and finally a high-priority human task.
- LLMs never call tools directly: the request type has no tool/function field. They return proposals; the ActionPolicy layer decides (auto, approval, or deny).
- Every attempt is recorded in append-only `llm_calls` with integer-paise cost, tokens, latency, redacted bodies and hashes; budget checks and a development-only response cache sit in front of the provider chain. The budget day follows `LLM_ACCOUNTING_TIMEZONE` (IST), a ₹0 budget allows only explicitly free providers, and a nightly audited purge enforces the owner's 90-day retention.

## Reliability patterns
Timeouts everywhere; retries with jittered backoff; circuit breakers per adapter; idempotency keys on every external write; transactional outbox; dead-letter queue with a dashboard; graceful degradation (competitor data missing -> quote anyway, flagged); feature-flag kill switches; schema migrations backwards compatible.

## Environments
`local` (Docker, synthetic data, mock adapters) -> `staging` (synthetic data, sandbox adapters) -> `prod` (`MODE=shadow`, then `live`). Config via environment variables and `config/business_rules.yaml`. Secrets never in the repo.

## Dashboard (`web/dashboard`)
Next.js App Router, TypeScript strict, server components by default. The browser holds an httpOnly, `SameSite=Lax` cookie named `travelos_dashboard_session` that carries the API access token; every API call is made from the Next.js server with `Authorization: Bearer`, so no token or API location reaches a client bundle and there is no client-side authorization to bypass. The shell re-reads `GET /auth/me` on each request and redirects to `/login` when the API rejects the session; if the API is unreachable it shows an "API unavailable" screen instead of a stale shell. `/approvals` shows the work queue from `GET /approvals?status=pending` and `GET /human-tasks?status=open`, with a link from each approval row to its review screen; the API decides which tasks a role may see, and a `403` on the task list degrades to approvals only rather than hiding the page. A review subject comes from `GET /approvals/{id}/subject`, which rebuilds the stored quote, calculation, revision diff, itinerary, extraction and original messages without recomputing any price; the customer conversation part is gated on `crm:read`. `/approvals/[id]` renders that subject and offers approve/reject with a reason through a server action that posts `POST /approvals/{id}/decision`; the API still enforces role, self-approval and four-eyes rules, and a missing subject or a non-pending request disables decision controls. Edit-in-place arrives in 017d: `GET /drafts` (CRM_READ) lists drafts with a server-computed `editable` flag, `PATCH /drafts/{id}` (CRM_WRITE) changes only the body of a draft that is unsent, undecided and has no approval attached, and `/crm/timeline` accepts an optional `conversation_id` filter. Editing never sends. `/inbox` reads `/crm/timeline` and `GET /drafts`, opens one thread with `conversation_id`, and edits drafts through a server action calling `PATCH /drafts/{id}`; the draft card's `editable` flag comes from the API, and the save action never sends a message. The 017e1 owner panel at `/controls` reads `GET /admin/flags` and writes through `PUT /admin/flags/{key}`; only the owner sees controls, and a switch held off by the deployment cannot be enabled there. An axe-core gate runs on login, shell, queue, inbox, review and controls in Playwright; Lighthouse 12 accessibility scored 100 on those screens both fail-closed and populated through the mock API. A separate `e2e:flows` suite drives approve, reject, draft edit and escalation against a committed in-memory API stub on its own ports. Production requires `API_BASE_URL` (the server refuses to call an unconfigured API); `MODE` drives the environment badge and `SESSION_COOKIE_SECURE=false` exists only for the local http stack. `make web-check` runs lint, unit/component tests, typecheck and build; `make web-e2e` runs the Playwright suites.

## Public site (`web/site`)
A separate Next.js app from the dashboard so the public surface can be cached, indexed and deployed independently. 029a ships the shell only: home, destination index/detail, packages index/detail and a placeholder privacy notice, all generated from `lib/content.ts`. Every word of copy, the brand name and the logo are synthetic placeholders marked `TODO(owner)`; nothing is approved for launch. No numeric price appears anywhere — a package says "Price on request" because a public price may only come from a verified, unexpired quote snapshot (027a). The site URL comes from `SITE_URL` and falls back to a local origin, so no domain is invented. WhatsApp is a user-initiated click-to-chat deep link built from `WHATSAPP_NUMBER`; when it is unset the page renders a configuration note instead of a number. Analytics is a consent-gated no-op: `lib/analytics.ts` refuses every event unless storage says `granted`, and the banner writes that choice with `useSyncExternalStore` (an `"unknown"` server snapshot prevents a flash for returning visitors). No third-party analytics script or ID is bundled. `metadataBase`, canonical URLs, OpenGraph, `sitemap.xml` and `robots.txt` are generated from the same env-driven base. The `/inquiry` page posts to the existing public `POST /channels/web-form` endpoint through a server-supplied `API_BASE_URL`; an unset value disables the form rather than inventing an API location. `components/attribution-capture.tsx` stores the first landing UTM/referrer/referral code in `sessionStorage` once per session, and the form forwards those values for 029b1's attribution row. Form submission does not grant marketing consent, and the only analytics event (`inquiry_form_submitted`) goes through the consent gate. Site changes stay behind the A1 publish gate. `make site-check` runs lint, typecheck, unit tests and build; `make site-e2e` runs the Playwright browser and axe suites; `make site-lighthouse` runs the built bundle through a 90-point performance/accessibility/SEO budget using Lighthouse's desktop preset (the simulated mobile CPU throttle on shared CI workers swings TBT by seconds between identical runs; axe covers mobile layout separately).

## Observability and ops (`src/travelos/observability`, task 037)
An in-process integer-only `Metrics` registry feeds deterministic alert rules for queue depth, error rate, approval latency, LLM cost and supplier health; every threshold is owner-supplied and a fired alert becomes an idempotent `ops_alerts` row with an audit entry, never a state change. Backup and deploy ports have only mocks: `backup(enabled=False)` and `deployer(enabled=False)` fail closed with NEEDS_CONFIG until the owner supplies hosting, budget, backup destination and credentials. Restore and rollback rehearsals create idempotent `ops_drills` rows; rollback requires an owner/admin role. `python -m travelos.observability.cli --mock ...` runs the rehearsal path and `make ops-check` wraps it. `docs/runbooks/ops.md` records the rehearsal steps; real deployment, uptime scraping and a true restore drill remain owner-blocked.

## Accounting exports (`src/travelos/accounting`, task 036)
A `WorkbookPort` has only a deterministic mock; `workbook(enabled=False)` fails closed with NEEDS_CONFIG until the owner supplies the master Excel/tax layout, Tally/Zoho format specs and accountant sign-off. `AccountingService` records idempotent `accounting_exports` rows for invoice updates, monthly/Tally/Zoho packs and a payments-vs-supplier reconciliation. Rows are neutral `Mapping` records (not a real workbook); reconciliation groups customer receipts from paid payment links against recorded supplier payments by currency and reports an integer-paise difference without inventing per-record matching. `python -m travelos.accounting.cli --mock-exporter ...` runs the neutral export; no file is written and no accounting system is contacted. A real side-by-side layout check remains blocked on the owner's workbook.

## Manager (`src/travelos/manager`, task 035)
`ManagerService` runs read-only sweeps that raise idempotent `manager_alerts` with human tasks: stuck inquiries (owner-supplied max age), due SLA timers, dead-letter outbox events and an open-task routing digest. Urgent paging goes through a `PagerAdapter` whose default is fail-closed NEEDS_CONFIG; only the deterministic mock exists. `evaluate_graduation` applies the docs/05 thresholds to recorded `autonomy_metrics` and writes `graduation_proposals` with owner human tasks. Promotions and demotions are proposals only — no stored autonomy policy is changed by the manager, and the existing owner-only policy endpoint remains the only way to change a level. `python -m travelos.manager.cli --max-stuck-age-minutes N` runs the sweep.

## Digests and recommendations (task 034)
`analytics/digests.py` renders a weekly digest from a traced `Metric` list: every number carries the query reference that produced it, and no LLM writes figures. `AnalyticsDigestService` builds that digest, optionally queues it as an encrypted `message_drafts` row only for a verified contact with valid channel/purpose consent, and turns owner-supplied margin/repeat thresholds into `analytics.apply_recommendation` A1 proposals. Applying a recommendation records the human id/time and changes nothing else — no ad budget or campaign is modified by code. `python -m travelos.analytics.digest_cli` (or `make analytics-digest ARGS="..."`) runs the job with required threshold arguments; no default business policy is assumed.

## Analytics (task 033)
`src/travelos/analytics/service.py` computes deterministic read models directly from operational tables (no writable mart tables, no LLM): revenue/margin by product from append-only ledger entries, funnel by inquiry day/state, lead sources from `lead_attribution`, destinations from requirement versions, campaign ROI/CAC from ad spend and conversions, repeat rate from bookings resolved through quotes to customers, agent workload, payment-schedule status counts and first-response seconds from encrypted channel messages. `GET /analytics/summary` allows CRM_READ or REPORTS_READ roles, but strips margin fields entirely for anyone except owner/accountant; all money values are integer paise. The dashboard `/analytics` page renders the sections and degrades to "unavailable" rather than showing stale figures.

## Lead attribution (029b1)
The public `POST /channels/web-form` endpoint accepts bounded UTM parameters (`utm_source`, `utm_medium`, `utm_campaign`, `utm_term`, `utm_content`), a referrer and a referral code alongside the existing name/contact/message fields. `inquiry/attribution.py` is pure normalisation: blank values become None, control characters and overlong values are rejected, and a referrer is reduced to `scheme://host[:port]` so a URL query cannot carry a visitor's email or phone into storage or the audit log. A referral code is stored as claimed; it is not resolved or validated against the CRM. For a fresh (non-honeypot, non-duplicate) submission, `inquiry/attribution_service.py` creates an `inquiries` row from the received web-form conversation and one `lead_attribution` row, and writes a `lead.attribution_recorded` audit entry with no contact values. Replays and existing inquiries never append a second row. The site form itself is 029b2; no browser code calls this endpoint yet.

## SEO content engine (`src/travelos/seo`) and published pages
Ideas come from two deterministic sources: a `SearchConsolePort` (only a mock exists; a real adapter fails closed with NEEDS_CONFIG until the owner supplies access and official docs) and the agency's own inquiries (destination names from stored requirement versions, never message text). `SeoService` creates pages with cited sources, runs owner-supplied uniqueness/length checks (no LLM), routes every page through a `seo.fact_check` human task, and requires an approved `seo.publish` A1 decision plus an owner-supplied daily cap before a page becomes public. Visa/legal pages additionally require staff verification. `GET /seo/pages` exposes only published pages. The public site fetches that endpoint at build time (best-effort: unreachable API yields no pages) to render `/content/[slug]` with JSON-LD and extend `sitemap.xml`; an owner config still gates actual deployment. `make seo-refresh` creates idempotent review tasks for published pages due for refresh; the recurring scheduler hook is not wired here.

## Cross-channel lead capture (`src/travelos/leads`, task 032)
Five untrusted webhook shapes (Instagram DM, Messenger, lead-ads, Google Business Profile messages and phone call-log entries) are normalized by pure code into mapped existing channels (`instagram`, `facebook`, `web_form`, `google_business`, `phone`). `LeadCaptureService` writes bodies through the encrypted channel service (idempotent by external id), creates an inquiry plus lead-attribution row for every fresh lead, and records an explicit marketing opt-in as a hashed `lead_consent_claim` with a proof reference — never as a CRM consent or a claim that submission itself grants consent. Cross-channel matches come from keyed contact fingerprints and are stored as `lead_identity_match` suggestions with a human task; no customer is merged here, and the LOCKED CRM merge approval flow remains the only merge path. All source adapters are mocks; `lead_source(enabled=False)` fails closed and no real webhook endpoint or auth flow is invented.

## Ads manager (`src/travelos/ads`, 031a)
`AdsAdapter` has only a deterministic mock; `ads_adapter(enabled=False)` fails closed with NEEDS_CONFIG until the owner supplies authorized ad accounts, developer tokens, official docs and absolute billing caps. `AdsService` creates A1-gated campaign drafts with human-written creatives, activates them only after an approved `ads.campaign_edit` decision, records idempotent spend events in integer paise with a currency, and refuses any spend that would cross an owner-supplied daily or monthly cap. Budget increases are A0 LOCKED owner-only: the service creates an owner human task and records the human's role/id/time; it never calls an adapter to raise a budget and cannot exceed an absolute owner ceiling. Owner-supplied anomaly thresholds trigger PAUSE only — no resume or budget action is autonomous. 031b adds A1-gated A/B tests with deterministic SHA-256 variant assignment and offline conversions built from confirmed bookings: a canonical key over the campaign/booking ids and stored lead-attribution facts is reproducible, and uploads go only through the mock adapter. `GET /ads/campaigns` and `GET /ads/conversions` are read-only CRM_READ endpoints for the dashboard `/ads` page; no endpoint creates campaigns, changes budgets or contacts an ad platform.

## Demo and eval tooling
`python -m travelos.eval.runner` prints the gate table and stores results per prompt version. `python -m travelos.replay.cli --count 20 --output-dir <dir>` (test mode only) turns synthetic inquiries into real quote PDFs; it never sends and never uses an ambient configured database. `python -m travelos.shadow.cli --replay-report <report.json>` diffs synthetic staff quotes against those results; its output is always pending human review.

## Security hardening and privacy workflows (`src/travelos/security`, `src/travelos/privacy`, task 038)
`RateLimitMiddleware` wraps the API outside CORS/request-context so limited (`429`) and unavailable (`503`) responses still carry request ids, security headers and CORS headers. It keys sliding-window buckets by a keyed digest of the direct client address with separate auth and general buckets, exempts health checks and `OPTIONS`, uses an in-memory store in test mode and Redis otherwise, and fails closed if the store errors. `RequestContextMiddleware` adds a strict CSP, `Cache-Control: no-store`, the existing security headers and HSTS when `secure_cookies` is enabled. `python -m travelos.security.scan` scans tracked files for secrets/PII without ever reading `.env`; `python -m travelos.security.encryption_check` verifies `EncryptedString`/`EncryptedDate` columns from raw SQL; `python -m travelos.security.red_team` runs the synthetic injection/PII-fishing suite and the unified eval runner records its gate.

`travelos.privacy` implements DPDP workflows as approval-gated stored-data operations. `snapshot.py` loads a deterministic, canonical-JSON snapshot of a customer's CRM row, contacts, consents, travellers, conversations, messages, inquiries, drafts and handoffs, plus a SHA-256 digest; approval proposals carry only that digest and counts. `PrivacyExportService` applies an approved `privacy.customer_export` request only when the rebuilt digest matches and returns stored data with no recomputation. `PrivacyErasureService` applies an approved LOCKED owner-only `privacy.customer_delete` request: it re-checks the owner role and digest, anonymises CRM/contact/traveller/message/draft/handoff fields in place, withdraws consents, writes an idempotent `privacy_erasures` journal row and leaves invoices, ledger, bookings and audit history intact. `RetentionService` fails closed with `NEEDS_CONFIG` unless the owner supplies all three `RETENTION_*` periods, then purges messages, traveller PII and analytics digests/recommendations past their cutoffs and audits the run. Routes live under `/privacy` (`privacy:export` for owner/agent, `privacy:erase` for owner only); the daily worker task `travelos.privacy.retention_purge` and `python -m travelos.privacy.cli retention` invoke retention. See `docs/THREAT_MODEL.md`.

## Repo layout
```
travelos/
├── AGENTS.md  opencode.json  README.md  Makefile  docker-compose.yml
├── .opencode/commands/       # /task /review /status
├── docs/  tasks/  prompts/  config/
├── src/travelos/<module>/{domain,services,adapters,api}
├── web/{dashboard,site}/
├── data/{synthetic,eval}/    # fake data only
├── migrations/  tests/{unit,integration,contract,eval,e2e}/
```
