# 07 Security & Compliance

> Engineering requirements, not legal advice. Have a lawyer/CA confirm the legal items below before going live; regulations and commencement dates change.

## Data classification
| Class | Examples | Rules |
|---|---|---|
| Restricted | passport no., DOB, payment references, documents/scans | Field-level encryption, never in prompts/logs, minimal access, retention limit |
| Personal | names, phones, emails, itineraries, messages | Encrypted at rest, redacted in logs, only `no_training` providers when sent to an LLM |
| Business | prices, margins, supplier terms | RBAC, audit |
| Public | blog/site content | — |
| Synthetic | everything in `data/` | The only data allowed with free-tier/training providers |

## Application security
- RBAC per endpoint; owner/accountant/agent/admin; least privilege; MFA for owner/admin.
- Argon2 password hashing, session hardening, CSRF protection, CORS allowlist, rate limiting, secure headers.
- Webhooks: signature verification, replay protection (timestamp + idempotency), IP allowlists where offered.
- Secrets in environment/secret manager; rotation procedure; secret scanning in CI; `.env` never committed or read by agents.
- Contact dedupe and suppression use normalized, channel-scoped HMAC-SHA256 fingerprints. The fingerprint key is domain-separated from the field-encryption key; rotating the root key requires a coordinated migration of encrypted fields and all fingerprints. Plaintext contact values never enter digest columns or logs.
- Dependency scanning and pinned versions; container images minimal and non-root.
- Backups: encrypted, daily, restore-tested monthly. RPO/RTO written down.
- Admin actions and exports audited; audit log tamper-resistant.

## LLM-specific security
- **Prompt injection**: all customer/email/web/supplier text is untrusted data, delimited, never in system prompts. The model returns proposals; code decides. No tool access from inbound text. URLs from messages are never fetched without an allowlist.
- **Data leakage**: redact PII before calls (placeholders); data-class vs provider-policy enforcement; no real data to free-tier providers; `llm_calls` stores metadata, token/cost counts and redacted text only, never the reversible placeholder mapping. Redacted rows are purged after 90 days (`LLM_CALL_RETENTION_DAYS`) by an audited maintenance task; the purge cannot be widened to UPDATE/TRUNCATE.
- **Hallucination controls**: schema validation; facts (prices, availability, policies, visa) come only from system data or approved KB, else "to be confirmed by staff".
- **Abuse**: per-contact rate limits, length limits, attachment scanning.
- Public web-form intake uses strict field-size validation, a honeypot, and a 10-minute source rate limit (5 accepted submissions). Shadow/live use an atomic Redis counter keyed by a keyed digest of the direct client address; test mode uses an in-memory limiter. Forwarded IP headers are not trusted. A Redis failure rejects intake closed. Form name/email/phone claims are not stored or linked to CRM identity until a verification flow exists; no consent is inferred from form submission.
- Web-form attribution (029b1) is bounded and privacy-limited: UTM values are length-checked and cannot contain control characters; a referrer is reduced to `scheme://host[:port]` so path, query and fragment never enter storage or audit rows. A `lead.attribution_recorded` audit entry contains only normalized attribution fields and the inquiry id, never name, email, phone or message text. Referral codes are treated as untrusted claims and are not resolved or rewarded here.
- The public site (029a) loads no analytics, pixel or third-party script at all. `lib/analytics.ts` drops every event unless the visitor explicitly accepted analytics, so "no tracking before consent" holds even before a provider exists. The 029b2 form emits only `inquiry_form_submitted` through that same gate; its event has no personal fields. Captured UTM/referrer/referral values are cleaned in the browser with the same limits as the backend (referrer reduced to origin) before being posted. The form states on the page that submitting an enquiry does not grant marketing consent, and no consent record is created by it. The consent choice is stored in the visitor's own browser (`travelos.site.consent.v1`); nothing is sent to a server. Rejecting analytics leaves the site fully usable. When a real provider is added later it must sit behind the same gate and must not be loaded until the choice is `granted`.
- Ops rehearsals (task 037) are mock-only: alerts are idempotent records that never change system state, and backup/deploy ports fail closed with NEEDS_CONFIG. A rollback rehearsal requires an owner/admin role, and a mock restore is never presented as a production restore. No host, cloud API, credential or real file is touched.
- Accounting exports (task 036) are neutral records only: without the owner's approved workbook layout, Tally/Zoho specs and accountant sign-off the port fails closed with NEEDS_CONFIG. No file is written, no real accounting system is contacted, and reconciliation reports integer-paise totals by currency without inventing per-record matches or tax rules.
- Manager alerts (task 035) never change workflow state or autonomy policy: stuck/SLA/DLQ findings are deduplicated alerts with human tasks, and graduation results are owner-facing proposals only. Paging is fail-closed without an authorized on-call configuration; the mock records a deterministic key and no real page is sent. Stuck thresholds are owner-supplied rather than defaulted.
- Digests (task 034) contain no LLM-generated numbers: every value is a `Metric` with a query reference, and a test asserts every digit in the rendered body is traced. Delivery requires a verified contact plus valid channel/purpose consent and creates only an encrypted draft behind an approval; no message is sent directly. Recommendations are A1 approval proposals; applying one records a human id/time and never changes an ad budget, campaign or config automatically.
- Analytics (task 033) is read-only and role-gated: agents or finance roles can see operational metrics, but margin fields are removed from the API response for anyone except owner/accountant rather than merely hidden in the UI. Every money value is integer paise and ratios are integer basis points; totals derive from the append-only ledger so a dashboard cannot invent revenue.
- Lead webhooks (task 032) are untrusted input. They are normalized to typed messages, stored with encrypted bodies and deduplicated by external id. An explicit marketing opt-in becomes a hashed claim with a proof reference, not a CRM consent record: no marketing consent is inferred from an inbound message or form. Cross-channel identity matches are suggestions with reason codes and a human task; customer merges remain LOCKED A1 through the existing merge flow. No plaintext phone or email is written to consent claims, audit rows or logs.
- Ads (031a) use integer paise with a currency code. Daily/monthly spend caps are owner-supplied and enforced before a spend row is written; a replayed external event is idempotent. Budget increases are A0 LOCKED owner-only: the service creates an owner human task and records a human id/role/time, never calls an adapter to raise a budget, and refuses any ceiling above the owner's absolute cap. Anomaly detection can only PAUSE through the mock adapter using owner-supplied thresholds; it never resumes, edits budgets or spends money. A/B tests are A1-approved with deterministic SHA-256 variant assignment (not random per request). Offline conversions are derived only from confirmed bookings and stored lead-attribution facts; a canonical SHA-256 key makes replay reproducible, and the mock upload records an external reference without contacting an ad platform. No real ad account or token is present.
- SEO pages (task 030) never source visa, tax or legal claims from model memory: each page must cite stored sources, pass a human fact-check through a `seo.fact_check` task, and hold an approved `seo.publish` A1 decision. Visa/legal pages additionally require a recorded staff verification, and publication is throttled by an owner-supplied daily cap. The Search Console port is mock-only and fails closed without owner-authorized access; no scraped or untrusted text becomes page content automatically.
- Red-team suite `tests/eval/test_llm_injection.py` runs in CI against `data/eval/llm_injection.jsonl` (see `08_TESTING_EVAL.md`).
- Sales replies are additionally red-teamed by `tests/eval/test_sales_reply_eval.py` against `data/eval/sales_injection.jsonl`: customer instructions cannot add a claim to a reply, a clean reply is not blocked by injection text, and a refund or visa request hidden in an instruction still hands off to a human. The guard is deterministic, so no inbound text can influence it.

## Privacy (India: verify with counsel)
- Digital Personal Data Protection Act 2023 and Rules: notice, purpose-limited consent, withdrawal as easy as giving, data-principal rights (access/correction/erasure), breach handling, special care for children's data (many travellers are minors: consent via parent/guardian), retention limits, processors/vendors agreements.
- Consent records are first-class (`consents`), with proof and source. Marketing consent is separate from transactional.
- Data retention schedule (configurable): quotes, bookings/invoices (tax/accounting retention), messages, passport data (delete after travel + legal retention), analytics.
- Customer export/delete workflow (approval-gated) with audit.
- Breach runbook including reporting obligations (DPDP, CERT-In timelines — confirm current requirements).

## Messaging & marketing compliance
- WhatsApp: opt-in required; approved templates outside the 24h window; honour quality rating; no purchased lists.
- SMS/voice: TRAI DLT registration and DND scrubbing; promotional vs transactional sender IDs.
- Email: unsubscribe link/header, sender authentication, suppression list.
- Ads/social: platform ad policies; ASCI advertising code; no misleading prices ("from" prices need conditions and dates); disclose AI-generated media where platforms require.
- Reviews/testimonials: genuine only; consent recorded; no incentives that violate platform/consumer rules.
- Cold outreach: OFF by default; legal basis recorded per list.

## Financial/tax controls
- GST/TCS logic from accountant-approved tables only; invoices numbered gaplessly per series; credit notes for corrections; no deletion of issued invoices (void + credit note).
- No card data stored (hosted payment pages only). Payment webhooks reconciled daily.
- Four-eyes on LOCKED financial actions above the threshold.

## Travel-industry controls
- Names exactly as per passport; validation of age vs fare type; supplier hold/ticketing deadlines tracked; fare-rule display (refundability) before acceptance; visa and health requirements are advisory "confirm with the embassy/official source" and human-verified.

## Operational security
- Kill switches for every outbound channel, scraper, ad account and social account.
- Incident runbooks: wrong message sent, wrong price quoted, double booking, leaked data, supplier outage, WhatsApp number restricted, payment mismatch.
- Access reviews quarterly; staff offboarding checklist.

## Payment webhooks (task 019a)
Gateway webhooks are verified with HMAC-SHA256 over the exact raw body and `hmac.compare_digest`; a missing secret or signature fails closed. Payloads are reduced to `event_id`, `gateway_ref`, `status` and `occurred_at` — no card or bank data is read or stored. Duplicate event ids are ignored, and an event older than the last applied one is recorded as `late` without regressing the link's status. A real provider needs owner-supplied official docs and sandbox keys; the mock gateway never contacts a network and never moves money.

## Customer portal links (task 022a)
Magic-link tokens are high-entropy values stored only as SHA-256 hashes; the raw token is never logged or persisted. Links expire at a bounded TTL and can be revoked immediately, and a revoked/expired token returns 404. The portal is read-only and token-gated; it exposes the stored document bundle to whoever holds the link, so links must be treated as customer credentials. No document is sent to a customer in this slice.

## Send eligibility for post-sales messages (task 024b)
Review requests (`postsales.review_request`, A2) and occasion messages (`postsales.occasion_message`, A1→A2) are checked for valid consent for the channel/purpose, a daily frequency cap and a half-open send window before any approval or encrypted draft is created. `postsales/compliance.py` is pure deterministic code: no LLM and no channel call. A refusal names only reason codes (`no_valid_consent`, `frequency_cap_reached`, `outside_send_window`). The default consent check is `ConsentService.can_send`; tests inject a synthetic checker. Nothing is sent.

## Campaigns and audiences (task 026a)
Migration `0033` adds `campaigns` (name, channel, status, approval), `campaign_templates` (A/B variant, template key, human-approved text) and `campaign_audiences` (contact/customer, targeted or excluded with a reason code). `build_audience` uses `ConsentService.can_send`, which already checks channel/purpose consent and suppression (DND); a non-consented contact is stored as `excluded` with `no_valid_consent` and can never be targeted. New audiences require the LOCKED A1 `campaign.audience` approval; a campaign only enters an approved envelope after a human approves it. A/B assignment is a deterministic SHA-256 of campaign and contact ids. No message is sent.

## Outreach controls (task 026b)
Migration `0034` adds one `outreach_controls` row per tenant: `global_stop` with a reason code and `cold_outreach_enabled` with a DB `CHECK (cold_outreach_enabled = false)`. A send is allowed only when the campaign is approved, the contact is in its targeted audience, global STOP is off, the frequency cap is not reached and the time is inside the send window. Auto-pause moves a campaign to `paused` when complaint or bounce basis-point rates reach owner-supplied thresholds; no threshold is assumed. Cold outreach cannot be enabled from code or a normal DB write — enabling it needs an owner decision, a recorded legal basis per list and a deliberate migration.

## Marketing content (task 027a)
Migration `0035` adds `content_ideas` (source type/ref from offers, festivals or seasonality, proposed date), `content_assets` (reference, source, licence, expiry, AI-generated flag) and `content_drafts` (channel, body, asset, price snapshot/claim, status, approval). Every price claim must match an unexpired `price_snapshots` row's `net_paise + taxes_paise` and currency; a missing, stale or mismatched snapshot blocks the draft in code and a DB constraint requires a citation for any claim. Assets must carry a non-blank licence; expired licences block drafts. Drafts open `social.post_priced` (A1) or `social.post_evergreen` (A1→A2) approval and are never published here.
