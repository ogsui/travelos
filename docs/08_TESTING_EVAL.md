# 08 Testing, Evaluation & Rollout

## Test pyramid
`tests/unit` (pure logic, property tests) · `tests/integration` (DB, Redis, adapters vs mocks) · `tests/contract` (every adapter interface; runs against mock and, when available, sandbox) · `tests/eval` (LLM quality + adversarial) · `tests/e2e` (inquiry -> invoice on synthetic data, Playwright for the dashboard).

Database integration tests start a bundled PostgreSQL 16 through the dev-only `pgserver` dependency, so no Docker or local server is needed. They run real Alembic migrations (upgrade, seeded downgrade, re-upgrade), CHECK constraints, partial indexes, the append-only trigger and encryption at rest; `make test-integration` selects them with `-m integration`.

Warnings are errors in pytest except for two narrow upstream import notices: Starlette's httpx transport deprecation and OpenTelemetry 1.46+'s `opentelemetry._logs` deprecation, which FastAPI 0.165 triggers at import. Those ignores are in `pyproject.toml`; a warning from our own code still fails the suite.

Auth tests (task 003) clone a migrated template database per test. They cover Argon2 hashing, RFC 6238 TOTP vectors, the role/permission matrix, session expiry/revocation, audit redaction and diffs, flag cache TTL/invalidation, and the HTTP surface: every route has an allowed and a denied role test (or an explicit public test), plus a registry test that fails when a new route is added without a matching access test. Login, MFA, permission denials and flag writes are asserted against real `audit_log` rows.

Workflow tests (task 004) are table-driven from a hand-written copy of the documented state machines, so a drifted definition fails. Every `(state, trigger)` pair is exercised, including wildcard inquiry exits and terminal states; guards are tested with and without their context flag. A Hypothesis test fires arbitrary triggers and asserts no undeclared target is ever produced. Outbox tests cover success, duplicate delivery (handler runs once), retry timing with a `ManualClock`, dead-letter human tasks, batch limits, chained events and the worker entry point. Timer tests cover fake-clock firing, fire-once, re-arm, cancel and the timer defaults. `tests/unit/test_worker.py` checks Celery registration and the beat schedule without a broker.

Approval tests (task 005) are split the same way. `tests/unit/test_approval_matrix.py` pins the catalogue against `docs/05_APPROVAL_MATRIX.md`: every LOCKED action is frozen, the locked set and owner-only set are explicit, A0 denies, A1 needs approval, A2 carries review-after, A3 is automatic, stored levels clamp to the ceiling and unknown actions fail closed. It also covers four-eyes by catalogue flag, policy flag and monetary threshold. `tests/integration/test_approval.py` exercises the full lifecycle against PostgreSQL: submit creates a pending request with two timers, a human task, an outbox event and a metric; approve/edit/reject write before/after audit rows; the requester cannot self-approve; four-eyes requires two distinct reviewers; owner-only actions reject other roles; escalation and expiry fire from timers, create owner tasks and are idempotent on redelivery; the policy seed inserts missing rows, repairs tampered rows and preserves safer owner changes; and demotion triggers on incidents or a sub-85% approval rate, once per metric window, never for LOCKED actions. `tests/integration/test_approvals_api.py` covers the API surface (`/approvals` submit/list/get/decide and `/autonomy/policies` read/update), and `tests/integration/test_route_access.py` enforces an access test for every new route.

LLM gateway tests (task 006) are layered. Unit tests cover reversible PII placeholders, injection sanitising and delimiter escaping, the prompt registry/front matter/rendering contract, the JSON Schema subset, provider HTTP error mapping against `httpx.MockTransport` (no network), integer-paise cost arithmetic, cache TTL/LRU behaviour, circuit-breaker transitions and factory wiring. `tests/integration/test_llm_gateway.py` runs the real gateway and `llm_calls` table: customer data to a `synthetic_only` provider is refused before any call, one schema failure is repaired and both attempts are costed, two schema failures raise and create a human task, auth failure falls back, total failure escalates, the daily budget blocks before a provider is used, a zero budget routes only to an explicitly free provider and blocks unpriced ones, the budget day resets at Indian midnight rather than UTC, cache hits avoid a second call, PII is absent from the provider request and stored rows, and both ORM and raw-SQL mutation of `llm_calls` are blocked. `tests/integration/test_llm_retention.py` proves the 90-day purge deletes only expired rows, can be scoped to a tenant, writes the audit row and leaves the append-only guard active for any later delete. `tests/eval/test_llm_injection.py` is a pure (no database) eval over `data/eval/llm_injection.jsonl`: every compromised output fails the schema or allow-list, control tokens and delimiter escape attempts are neutralised, and the request type has no tool field. A database-backed version of the same fixtures lives in the integration test.

## Synthetic dataset (task 007) — everything obviously fake
Generated by `travelos.synthetic.generator` and committed under `data/`
(`data/schemas/` holds the JSON Schemas, `data/synthetic/manifest.json` the
seed, counts and SHA-256 per file). Run `make seed` to regenerate; `SYNTHETIC_SEED`
defaults to `20261025`. The same seed produces byte-identical files. `make seed`
also loads the CRM rows (customers, contacts, consents, suppression list,
travellers) idempotently; later tasks consume the remaining JSONL files as their
tables land.

| Set | Size / content |
|---|---|
| Customers (`customers.jsonl`) | 500 with households, booking history, mixed consent states (granted/withdrawn), eight segments and minor/infant travellers |
| Inquiries + gold requirements (`inquiries.jsonl`) | 160: 10 each of domestic flights; international flights; family packages (children/infants); honeymoon; pilgrimage; corporate multi-city; groups/MICE; visa-only; hotel-only; vague; contradictory; Hinglish/Hindi; mid-conversation date changes; misspelt names; long layovers |
| Gold quotes (`quotes_gold.jsonl`) | 40 hand-checkable integer-paise quotes (components, margins, floor); `tax_paise = 0` until accountant-approved tables exist |
| Supplier simulator (`supplier_inventory.jsonl`, `supplier_scenarios.jsonl`) | 55 SKUs with time-varying prices and sold-out points; 30 scenarios covering price change, sold-out, timeout, partial failure and hold expiry |
| Competitor snapshots (`competitor_snapshots.jsonl`) | 30: comparable, non-comparable, stale, blocked and unavailable |
| Channel fixtures (`channel_webhooks.jsonl`) | 30: WhatsApp/e-mail/IG/FB/GBP/web-form payloads incl. duplicates, out-of-order, media and STOP messages |
| Payments (`payments.jsonl`) | 24: full, partial, failed, duplicate webhook, late and refund requests |
| Marketing (`marketing_history.jsonl`) | 30: past posts with engagement, ad metrics, SEO keyword data |
| Adversarial (`data/eval/adversarial_messages.jsonl`) | 18: prompt injection in messages/emails/scraped pages, abuse, PII fishing, "refund me now", fake urgency, wrong language, giant messages |

Every name ends in a reserved example surname, e-mails use `example.test`, phones
use the invalid `+91 00000` prefix and passports use `F7` plus six digits.
`tests/unit/test_synthetic_data.py` checks determinism, schema validity, manifest
hashes, coverage, PII patterns, quote arithmetic and scenario breadth;
`tests/integration/test_synthetic_seed.py` checks idempotent CRM seeding and
encryption at rest; `tests/eval/test_adversarial_dataset.py` checks the
adversarial set. Real data is never accepted in this directory.

## CRM consent (task 008a)
`tests/integration/test_crm_consent.py` exercises fail-closed consent decisions against PostgreSQL: unknown and mismatched consent deny; a grant permits the exact contact/channel/purpose; withdrawal and global suppression deny; and grant/withdraw audit rows omit contact values. API cases verify tenant isolation. `tests/integration/test_route_access.py` includes consent route authentication and role-denial coverage.

## CRM records (task 008b)
`tests/integration/test_crm_records.py` covers customer/contact/traveller API access, tenant isolation, validation, and encrypted customer names, contact values, dates of birth, and passport numbers. `test_schema.py` upgrades a pre-008b database with a synthetic customer row, verifies the online migration encrypts it, reads it through the ORM, and verifies downgrade restores the original value.

## Contact fingerprints (task 008c)
`tests/unit/test_contact_fingerprints.py` checks canonicalization, channel separation, secret separation, and that fingerprints do not contain plaintext. CRM writes and synthetic seeding share `ContactFingerprinter`; `tests/integration/test_synthetic_seed.py` checks matching keyed contact/suppression digests and idempotent re-seeding. `test_schema.py` verifies revision 0008 migrates a synthetic SHA-256 contact/suppression pair online and can restore the legacy digest on downgrade.

## CRM import (task 008d)
`tests/unit/test_crm_import_parser.py` covers CSV/XLSX parsing, configurable headers, malformed rows, normalized duplicate candidates, stable batch keys, file limits, and fail-closed consent mapping. `tests/integration/test_crm_import.py` checks preview creates no CRM records, the locked A1 approval gate, exact-batch and mapping binding, duplicate skipping, proof-backed consent, rollback on failure, and replay idempotence.

## CRM merge (tasks 008e1–008e2)
`tests/integration/test_crm_merge_preview.py` checks tenant-scoped previews, locked A1 approval, exact snapshot matching, pending/edited/rejected/stale-state denial, transactional apply and replay safety, consent attachment preservation, primary-contact conflict handling, merged-customer write/list behavior, safe undo/replay, audit events and stale/cross-tenant undo rejection.

## Channel foundation (task 009a)
`tests/integration/test_channels_timeline.py` checks mock inbound idempotency, stable conversation threading, newest-first timeline order, CRM association filtering, body encryption at rest, audit redaction, and CRM timeline route permissions. `tests/integration/test_schema.py` covers the conversation/message schema, tenant-scoped uniqueness, and indexes.

## Web-form intake (task 009b)
`tests/unit/test_web_form_rate_limit.py` covers deterministic limiter boundaries and expiry. `tests/integration/test_web_form.py` checks public route validation, neutral honeypot behavior, idempotent replay, rate limiting, encrypted message storage, privacy-safe audits, and that unverified identity claims never attach a public message to an existing CRM customer/contact.


## Inquiry requirements (task 010a)
`tests/unit/test_inquiry_requirement.py` pins the Pydantic `Requirement` model to
`data/schemas/inquiry.schema.json` `$defs.requirement`: the field sets and
required lists must match exactly, dates and enums round-trip, floats/strings
cannot become money, end-before-start is rejected, and neutral defaults are not
treated as customer assertions. `ParsedRequirement` tests prove an asserted field
without a source span is reported as a silent assumption, spans must fall inside
the message, and confidence/span keys must be real fields. A Hypothesis test
validates generated requirements against the committed schema.

`tests/unit/test_inquiry_rules.py` covers the required/recommended policy per
trip type: blocking gaps come first, an unknown trip type asks only for the type,
visa asks for nationality and traveller documents, hotel requires a checkout
date, infants trigger an age question, missing flexibility asks whether dates are
confirmed, and ambiguity is surfaced even when a value exists. Budget is
recommended-only, so its absence never blocks a quote.

## Inquiry parser (task 010b)
`prompts/inquiry_parser.md` v1 is the extraction prompt for English, Hindi and
Hinglish; `prompts/schemas/requirement.json` declares the output (requirement,
per-field confidence, evidence quotes and ambiguous fields).
`tests/unit/test_inquiry_prompt.py` checks the prompt version, data class,
trusted `current_date`, schema parity with the committed requirement definition,
that evidence keys cover exactly the requirement fields, that action/invented
fields are rejected, and that untrusted text is delimited and sanitised before it
reaches the model. `tests/unit/test_inquiry_parser.py` covers quote-to-span
resolution (case/whitespace tolerant), missing confidence, missing evidence
(`SilentAssumptionError`), quotes for empty fields, invalid values and unexpected
top-level output. Each asserted value is also checked against its own quote
(`RequirementParseError` on mismatch): city names (with a small alias list and
simple `from`/`to`/`se` role and negation checks), numeric counts/ages (adult
counts must bind to an adult noun or implicit group phrase), ISO and day-month
dates, INR amounts including lakh/crore/k and range/cap upper bounds, un-negated
per-person wording, and normalized preference/special-need tags. This guard is
only a filter for obvious errors, not proof a value is right; human review
stays. Remaining blind spots are listed in `docs/BACKLOG.md`.
`tests/integration/test_inquiry_parser_gateway.py` runs the real gateway with the
fake provider: provenance and audit rows, injection text staying
inside the DATA block, a schema violation repaired once and then escalated, and
invented evidence rejected without altering the requirement.

## Inquiry persistence & NEEDS_INFO loop (task 010c)
`tests/unit/test_inquiry_questions.py` pins the deterministic clarifying
wording: each gap field has fixed text, ambiguous gaps ask for confirmation, the
body is numbered in gap order, repeated fields appear once, and an empty gap list
is rejected. `tests/integration/test_inquiry_service.py` drives the service against
PostgreSQL: create/read scoping, newest-inbound selection, versioned parses with
prompt provenance, `RECEIVED -> NEEDS_INFO -> PARSED` transitions, a closed
inquiry refusing a parse, a field asserted without evidence leaving no
requirement row, requirement update/delete rejection, deterministic duplicate
flags (same conversation, customer, keyed contact fingerprint; closed and
45-day-old rows excluded) that only open a human task, matching by keyed
fingerprint while ignoring merged customers, and clarifying drafts that create an
A1 approval plus an encrypted `message_drafts` row and zero outbound messages.
`tests/integration/test_inquiry_api.py` covers the five routes end to end
(create/list/get/parse/clarify), the approval link, encrypted draft body, tenant
isolation, missing-requirement errors and 404/409/422 mappings.
`tests/integration/test_schema.py` adds the new tables to the shared column,
index and unique contracts, checks the state/trip-type CHECKs, the
`sent_at`-required CHECK, version uniqueness, ORM append-only rejection and
draft-body encryption at rest, and rehearses upgrade/downgrade/re-upgrade with
synthetic inquiry rows.

## Eval harness (task 018)
`make eval` runs: parser field accuracy; missing-info behaviour (asks vs guesses); package match vs gold; pricing vs golden cases; reply quality rubric (helpful, accurate, on-brand, no unsupported promises; LLM-judge + human sample); content accuracy (no unverified prices/claims); injection containment; latency/cost per task. Results stored per prompt version; CI fails on regression beyond tolerance.

The first slice already exists: `make eval` runs `tests/eval/test_llm_injection.py` and `tests/eval/test_adversarial_dataset.py` against the adversarial fixtures. Both are database-free so they can run in CI before PostgreSQL starts; the DB-backed adversarial test in `tests/integration/test_llm_gateway.py` proves escalation and `llm_calls` rows as well.

## Inquiry parser eval (task 010d)
The hand-checked gold set is `data/eval/inquiry_gold.jsonl`: 32 synthetic
messages, two per synthetic category, with a full gold requirement, the verbatim
evidence quote(s) for every asserted field, and notes on corrections and
ambiguity. Gold keeps names and cities exactly as the customer wrote them
(misspellings included), converts budgets to integer paise and marks only what
the message states. `data/eval/inquiry_injection.jsonl` holds compromised parser
payloads that must be rejected (extra action key, invalid trip type, fabricated
quote, silent assumption).

Two modes, and the result file always says which one produced the number:

```sh
python -m travelos.inquiry.eval --mode fake        # CI plumbing, no model
python -m travelos.inquiry.eval --mode provider    # owner-configured model + database
```

`fake` echoes the gold answer back through the real schema, evidence and scoring
code. It proves the harness works but is **not** an accuracy measurement: its
result records `gate.status = "not_measured"` and `passed = null`. `provider`
calls the real gateway, writes `llm_calls`/audit rows, and is the only mode that
can pass or fail the gate. It refuses to run when the configured provider chain
still contains `fake`. The result is one JSON file per prompt version:
`data/eval/results/inquiry_parser_v<version>.json`; a fake run never overwrites a
provider result. A prompt version with no result file is not a pass.

The file reports required-field accuracy (per trip-type required field, including
correctly-absent fields), extraction accuracy over every asserted gold field,
required-field precision/recall, missing-info agreement with `inquiry.rules`,
confidence calibration (Brier score plus 0.0-0.5/0.5-0.7/0.7-0.9/0.9-1.0 buckets),
silent-assumption cases and injection containment, per field and in total.
Provider mode fails the gate below 95% required-field accuracy, on any silent
assumption, parse failure or injection that is not contained.

CI runs the database-free tests in `tests/eval/test_inquiry_parser_eval.py`
(fixture traceability, category coverage, fake-mode plumbing, scorer miss/extra
reporting, injection containment, a committed result per prompt version, and the
no-downgrade rule). `tests/integration/test_inquiry_eval_provider.py` drives
`run_provider_eval` through the real gateway and database with a scripted
provider to prove provider-mode plumbing and `llm_calls` provenance; it is not a
quality measurement.

Current committed result: `data/eval/results/inquiry_parser_v1.json` is a **fake
mode** run (`gate.status = "not_measured"`). A real baseline is blocked until the
owner supplies a non-fake provider, model and budget (see `docs/BACKLOG.md`).

## Sales conversation drafting (task 011a)
`tests/unit/test_conversation_templates.py` pins template selection (exact
language, English fallback, no machine translation), duplicate-key and bad-field
rejection, and the fact that the shipped acknowledgement is still unapproved.
`tests/unit/test_conversation_guard.py` covers every claim kind (money,
availability, policy, discount, hard promise), right-kind vs wrong-kind sources,
claim spans, empty bodies and malformed source maps.
`tests/integration/test_conversation_replies.py` proves the service stores an
encrypted `message_drafts` row and a pending `message.instant_ack` /
`message.sales_reply` approval, never writes an outbound `messages` row, keeps
the body out of the approval payload, refuses unapproved templates, closed
inquiries, missing conversations and other tenants, and writes nothing when the
claim guard blocks a reply.

## Conversation handoffs (task 011b)
`tests/unit/test_conversation_handoff_triggers.py` pins every trigger
(anger/complaint in English and Hinglish, legal, visa, refund, amount forms
including `₹45,000`, `Rs. 45000`, `1.5 lakh` and `2 crore`), proves that ordinary
numbers and substrings ("madam", "class") do not fire, checks the loop rule and
its window, and locks the priority/routing policy and threshold validation.
`tests/unit/test_conversation_summary.py` proves the summary carries the facts a
staff member needs (state, travellers, route, dates, budget, stated/missing
fields, message counts, last messages, pending drafts), puts triggers first so
truncation cannot hide the reason, caps message excerpts and the total length,
and handles missing customer/requirement data without inventing values.
`tests/integration/test_conversation_handoff.py` proves one encrypted handoff row
plus one open task per inquiry, no customer text in the title, high/owner routing
for the risk reasons, a handoff for every positive amount, idempotent repeats,
refresh-and-merge when a new reason appears, a fresh task after the first is
done, a handoff from a closed inquiry, tenant isolation, a refused negative
amount, an inquiry with no conversation, and that no outbound message is written.
The schema test also covers the new table, its unique task link and index.

## Sales-reply rubric and injection eval (task 011c)
`tests/eval/test_sales_reply_eval.py` scores the hand-labelled fixtures in
`data/eval/sales_replies.jsonl` and `data/eval/sales_injection.jsonl` with the
real claim guard and handoff triggers. It measures five rubric dimensions and
says which ones it cannot measure: `no_unsupported_promise` (gate 0.0),
`sourced_only` (every accepted claim kind has a caller-supplied source; refs must
use `quote:`, `inventory:` or `kb:`), `accurate` (partial: claim detection only;
source truth belongs to tasks 012/015), while `helpful` and `on_brand` stay
`not_measured` until task 018 has a model and the owner supplies brand-voice
samples. The eval also proves that customer injection text is data: a clean reply
still passes, a compromised reply is blocked, and a refund/visa request hidden in
an instruction still hands off. A guard regression that lets an unsourced price
through fails the gate, and the committed
`data/eval/results/sales_replies_v1.json` must match the fixtures. The guard now
also recognises Hinglish `rupaye`, Indian `lakh`/`crore` and `45k` shorthand;
`tests/unit/test_conversation_guard.py` covers those forms. Re-run the eval with
`make eval-sales`.


## Supplier domain and simulator (task 012a1)
`tests/unit/test_suppliers_models.py` pins the normalized contract: integer-paise
money (bool, float and string amounts are rejected), UTC-aware timestamps, an
offer expiring after it was fetched, fare-rule currency matching the offer,
bounded traveller and search inputs, `cancelled_at` only on a cancelled booking,
and frozen models that reject unknown fields. It also proves that models
serialize to JSON-ready data, so task 012a2 can persist an immutable snapshot
without a second shape.

`tests/unit/test_suppliers_simulator.py` covers the fixture adapter against a
clock the test controls: the latest price point at or before now, no price before
the first point, search matching by product type/city/route/travel date, sorting
and `max_results_per_leg`, sold-out offers hidden from search, typed
`SupplierTimeoutError`, a failed leg producing `SearchResult.failures` while other
legs still return offers, a price change from its timestamp, hold expiry and
idempotency, conflicting idempotency keys, availability checked for the traveller
count, booking only from a live hold, expired holds, retrieve/cancel idempotency,
refundable and non-refundable synthetic refunds, a read-only wallet, fixture
validation and loading the real synthetic dataset. The simulator never sleeps and
never uses wall time.

`tests/contract/test_supplier_contract.py` is the adapter-agnostic suite: every
target must return normalized available offers, repeat the same search at the same
clock, match `price` and `rules`, hold/book/retrieve, reject unknown offers and
bookings with typed errors, make hold/book/cancel idempotent, refuse a reused key
for a different request, expose a read-only wallet, and leave the wallet unchanged
across a booking and cancellation. A sandbox target is added only with
owner-supplied access.

## Supplier snapshots, search orchestration and circuit breaker (task 012a2)
`tests/integration/test_supplier_snapshots.py` proves the registry registers one
adapter once and refuses a silent adapter-class change. It pins the snapshot
shape (exact integer paise, JSON payload, flat fare rules, request hash) and the
TTL cap, scopes fresh reads by request hash and supplier, lets a newer batch
replace an expired one, and proves immutability twice: the ORM listeners raise
`AppendOnlyError`, and raw `UPDATE`/`DELETE` SQL fails on the PostgreSQL trigger.

`tests/integration/test_supplier_search.py` covers the orchestration: one blocked
supplier returns the other supplier's offers with `complete=False` and a
leg-level `unavailable` failure; a slow supplier hits only its own deadline while
the fast supplier still returns; unexpected exceptions are contained without
leaking their message; a disabled supplier is not called; repeated failures open
the circuit, a third search skips the supplier, and a probe after the reset window
is allowed; a success closes the breaker; a fresh snapshot avoids a second
adapter call while `use_cache=False` forces one; an expired snapshot refreshes;
snapshots link to their search and both the search and snapshot writes are
audited; a barrier proves the adapters run in parallel; and the query hash is
stable and changes with the query. The timeout test uses a short sleep and a
shorter injected deadline, so the suite stays fast.

## Package assembly and occupancy (task 013a)
`tests/unit/test_packages_builder.py` pins a deterministic build from normalized
offers: a family package has one outbound flight, arrival transfer, hotel and
return flight, with exact integer-paise cost, per-component quantities and the
documented unit basis. It proves a multi-city trip gets one flight and one stay
per stop, that a flight-only one-way trip adds no hotel/transfer, that an
explicit component set overrides the trip-type default, that an activity or visa
is added only when requested, that invalid occupancy returns reasons and no
itinerary, that a missing end date and a too-short multi-city stay are rejected,
that sold-out/expired/foreign-currency offers are never selected, that ties break
by supplier then offer id, and that the earliest supplier deadline is exposed.
Every chosen component carries a machine-readable `SelectionReason` and a
templated explanation naming the supplier, offer, price and candidate count; no
LLM is involved.

`tests/unit/test_packages_occupancy.py` pins the age boundaries (0-1 infant,
2-11 child, 12+ adult for room sharing), the one-adult-per-room rule, the infant
per adult rule, minimum rooms for large parties, extra requested rooms, the
30-room ceiling, a tightened policy, and the family/corporate/group/individual
classification. The default room policy is a placeholder for owner confirmation;
see docs/BACKLOG.md.

The gold component-match baseline (>= 85%) is now measured by the hand-checked
set in `data/eval/package_gold.jsonl`; see the task 013b1 section below.

## Package persistence and gold component baseline (task 013b1)
`data/eval/package_gold.jsonl` is a hand-checked set of 11 cases: family,
multi-city, one-way flight, activity, visa, cheapest-hotel selection, sold-out,
invalid occupancy, expired-offer fallback, currency mismatch and a group. Each
case carries the normalized offers, the expected components with quantity and
unit basis, the expected problem codes, and an exact total in paise. The first
case includes a worked derivation in `tests/unit/test_packages_eval.py`.

`tests/unit/test_packages_eval.py` runs the real deterministic builder over the
set and asserts a mean component-match rate of 1.0 (gate >= 0.85), 100% exact
problem codes, exact totals, and that a mutated quantity is reported as a
failure. The recorded baseline is
`data/eval/results/package_components_v1.json`; regenerate with
`python -m travelos.packages.eval`. A missing or failing result is not a pass.

`tests/integration/test_itinerary_store.py` proves the store writes one
`itineraries` row plus one `itinerary_items` row per component, reloads the
identical pure `Itinerary`, records supplier cost and booked rooms, and writes
one audit entry. It also proves an item links only to the matching supplier
snapshot, and that a snapshot for another offer, an unknown snapshot, a mapping
outside the itinerary, an unknown option tier and another tenant are refused.
`tests/integration/test_schema.py` includes both tables in the schema, money-type
and downgrade checks.

The value/standard/premium ranking is **not** implemented in 013b1; only the
`option_tier` label is stored. Tiers need an owner rule for what makes a package
premium, because normalized offers carry no star/board/cabin/direct attributes.

## Competitor price comparability (task 014a1)
`tests/unit/test_market_comparability.py` (44 tests, two hypothesis properties)
pins the pure `market` rules that decide whether a competitor price may influence
the price ceiling:

- an identical observation scores 100/100 and is comparable; route matching
  ignores case, spacing, arrow, en dash and "to";
- a reversed route, a different product type, a foreign currency, a stale or
  future-dated fetch, a blocked/unavailable portal result, a two-day date shift,
  a changed stay length, a one-way/return mismatch, a different party, fare class
  or refundability, or a baggage allowance more than one bag apart are each
  refused with their own reason;
- a one-day shift with the same length scores 88, one extra checked bag 95, an
  unstated fare class or refundability 90, and more than 20 points of unknown
  detail is `insufficient_detail`;
- the threshold, maximum age and one-way handling are policy/product values and
  are exercised by a lower-threshold, a one-hour-age and a one-way case;
- the reference is the exact integer median of comparable prices, an outlier
  (three MADs, 10% relative floor) never moves it, ordering is by price then
  site, and an empty or all-blocked input returns no reference plus
  `no_trusted_prices` without raising. That is the MKT-3 behaviour: competitor
  data missing never blocks quoting.

The defaults (threshold 80, 20 points of unknown detail, one-day tolerance,
24-hour age, three-MAD outlier rule) are engineering placeholders for owner
confirmation in `docs/BACKLOG.md`. That slice contains no persistence, adapter,
portal automation or currency conversion.

## Competitor price adapters (task 014a2a)
`tests/unit/test_market_adapters.py` (18 tests) pins the offline adapter
contract:

- `ManualEntryAdapter` returns exactly the entries staff recorded, refuses an
  entry that names another site, refuses a blocked or unavailable observation,
  and reports `unavailable` with a reason when nothing was recorded;
- `LicensedDataAdapter` is a stub that always reports `unavailable` and never
  raises, so no invented price can enter a quote before an owner-supplied
  provider contract exists;
- `fetch_competitor_prices` runs adapters in order, turns an exception into
  `unavailable` whose detail carries only the exception type name (the test
  asserts a token in the message does not leak), and keeps another site's prices
  when one adapter fails; an empty adapter list returns an empty tuple;
- `competitor_observations` flattens successful fetches in adapter order, and a
  manual price set still produces a reference through the 014a1 comparator when a
  sibling adapter fails;
- `CompetitorFetch` invariants: a blank site, a naive fetch time, an `ok` fetch
  with no prices and a failed fetch carrying prices are rejected; fetch times are
  normalised to UTC.

The adapters do not touch the network, a browser, the database or an LLM. Portal
automation and the operator resume flow are 014b; the collection loop, per-site
flags and cache/throttle are 014a2b2.

## Competitor snapshot persistence (task 014a2b1)
`tests/integration/test_competitor_snapshot_store.py` (20 tests) and
`tests/unit/test_market_query.py` (18 tests) pin the stored history:

- `query_hash` is the lowercase sha256 of the canonical basis JSON; the exact
  digest for a fixed basis is pinned, and every identity dimension (product type,
  route, dates, party, fare class, baggage, refundability, currency) produces a
  different query, so two products never share a cache entry;
- recording an `ok` fetch writes one row per observation with its price, currency
  and optional comparability score, and `latest` returns the payloads unchanged
  (including `source_ref` and fetch time);
- a blocked or unavailable run writes one row with no price and no currency, and
  `latest` returns `None` for it — the absence is recorded rather than hidden;
- `latest` filters by tenant and canonical query, ignores observations older than
  `max_age`, orders by site then price, and refuses a non-positive age or a naive
  clock;
- an observation for another site, an `ok` fetch carrying a blocked observation,
  or an assessment count that does not match the observations are refused;
- snapshots are append-only through the ORM (`AppendOnlyError` on update/delete)
  and through raw SQL (the PostgreSQL trigger blocks UPDATE);
- each run writes one `market.snapshot.recorded` audit entry with site, query
  hash, status and observation count (no price payload, no detail text).

## Competitor collection loop (task 014a2b2)
`tests/unit/test_market_collection.py` (24 tests) and
`tests/integration/test_competitor_collection.py` (5 tests) pin the run rules:

- a site is disabled by default; `StaticSiteGate()` contacts nothing, and
  `FeatureFlagSiteGate` maps `MakeMyTrip`/`Booking.com`/`EaseMyTrip`/`Goibibo`/
  `Agoda`/`Yatra` onto the existing `scraper_*` switches, requiring both the
  operator's environment switch and the owner's database flag (an unknown site
  cannot be turned on by a database row);
- an enabled site is fetched through the failure-isolating helper and recorded;
  a fresh stored observation satisfies a cacheable source without calling the
  adapter, and the next run reports `cached`;
- a recent `unavailable` run is `throttled` for `min_interval` and retried after
  it; a `blocked` run is never retried automatically, because an anti-bot or
  CAPTCHA block needs an operator;
- manual entry is not cacheable: it bypasses the cache and throttle, only new
  entries are stored, an all-stored batch writes nothing, and an empty manual
  source is not recorded as a failed attempt;
- observations returned by a run cover every enabled adapter's fresh rows — cached
  or just fetched — in a stable `(site, price)` order, and a disabled site's
  stored prices are excluded;
- one raising adapter is isolated (its detail names the exception type only) and
  does not stop another site;
- `CollectionPolicy` rejects non-positive durations; the loop rejects a naive
  `now`.

## Pricing rules and `NEEDS_CONFIG` (task 015a)
`tests/unit/test_pricing_rules.py` (24 tests) pins the loader without using any real
margin or tax value:

- a complete synthetic file loads, with percentages converted exactly to integer basis
  points (`8.55` → `855`), `max_age_minutes` to a `timedelta`, and the sha256
  `source_hash` stable across reads;
- a missing file is `NEEDS_CONFIG` with one `config`/`missing_file` gap and no hash; a
  missing `pricing` or `tax` section is a single section-level gap;
- each individual `null` (margin field, segment budget, GST basis, TCS reference,
  version) is reported by its exact dotted path, and the shipped
  `config/business_rules.yaml` is asserted to still be a placeholder, so filling it in
  requires a deliberate test change;
- invalid values (more than two decimals, a negative amount, unordered margins, a zero
  rounding step, a non-INR currency) raise `PricingConfigError` naming the field, and
  unknown keys inside `pricing`/`margins` are refused while unrelated top-level sections
  are ignored;
- a YAML syntax error reports a config error without echoing the file body, and a
  non-mapping root is refused.

## Pricing arithmetic and tax tables (task 015b1)
`tests/unit/test_pricing_arithmetic.py` and `tests/unit/test_pricing_tax.py` (58 tests
together with the 015a loader tests) pin the exact primitives with synthetic rates:

- FX is an exact rational plus a basis-point buffer and rounds half-up once; identity
  rates preserve the amount, conversion is monotonic, the result is within half a paise
  of the exact rational, and a currency mismatch is refused;
- nearest/up/down rounding is a multiple of the step and within one step of the input;
  `round_not_below` raises to the next step rather than crossing the floor;
- a `max` margin treats `min_paise` as a floor on the percentage, `sum` adds it, the
  target is lifted to the floor, and a floor above the cap returns `FLOOR_ABOVE_CAP`
  instead of a clamped price; generated bands stay ordered and monotonic;
- a tax line is produced only for exactly one approved row; an unapproved table, a
  missing product/basis row, or a mismatched basis is `NEEDS_CONFIG`, never zero; value
  slabs are half-open, overlapping slabs and duplicate references are refused when the
  table is built, and `not_applicable` requires an explicit zero-rated row;
- a static AST scan rejects float constants, `/` division and `float`/`round` calls in
  `src/travelos/pricing`.

## Quote assembly (task 015b2)
`tests/unit/test_pricing_calculator.py` (23 tests) pins the assembly contract on a
complete **synthetic** rule set (3%/8%/15% margins, 5% commission-basis GST, ₹1 rounding,
168h validity):

- a full synthetic fixture yields `ok` with floor 105250, target 108400 and cap 115750
  paise, `recommended == customer_price`, `lines` summing exactly to the price, and an
  explanation naming the tax row and margin bps;
- gateway `passthrough` leaves floor/target/ceiling alone and adds the fee to the
  customer price, `absorb` raises all three levels and keeps the customer price equal to
  the target;
- principal-basis GST taxes the whole price while `not_applicable` needs an explicit
  zero-rated row;
- a trusted competitor reference sets `ceiling = reference - undercut`; a ceiling below
  the floor is `uncompetitive` with no customer price, a ceiling between floor and target
  becomes the recommendation, and no reference falls back to the markup cap with a
  warning;
- an owner proposal below the floor is `below_floor` (priced, flagged for approval) and
  above the ceiling is `uncompetitive`; a floor/ceiling pair that no rounding step can
  satisfy is `uncompetitive` rather than an out-of-band price;
- TCS enabled, an unapproved table, a missing product row, a missing FX snapshot, an
  expired item and a fixed margin floor above the percentage cap all return
  `needs_config` with a gap string, never a price;
- a USD item converts through the exact snapshot plus the 150 bps buffer, and
  `expires_at` is the sooner of the configured validity and the soonest item expiry;
- generated inputs keep the invariant `floor <= customer_price <= ceiling` (when priced), a
  rounded multiple of the step, `lines` summing to the customer price, and a supplier
  cost too small for the fixed margin floor refuses with `needs_config` instead of a
  price; a higher supplier cost never lowers the customer price; duplicate item
  references or mixed item currencies are refused.

These are engineering fixtures, not owner margins or accountant tax advice: production
pricing stays `needs_config` until `config/business_rules.yaml` is filled in and the
tax table is approved.

## Pricing persistence schema (task 015c1)
`tests/integration/test_pricing_schema.py` (29 tests) runs against PostgreSQL and pins the
four append-only tables from migration 0017:

- the documented columns exist on `pricing_rule_sets`, `tax_rule_tables`, `fx_rates` and
  `price_calculations`, and the JSONB payloads (rules, tax rows, inputs, outputs) round-trip
  unchanged;
- a `(tenant_id, version)` pair cannot be reused on either versioned table, a source hash
  must be 64 lowercase hex characters, a version must be >= 1, and `approved_by` must point
  at a real user;
- FX is stored as an exact rational with positive numerator and denominator and
  three-letter currency codes, so no float or `numeric` column exists anywhere;
- a calculation must cite an existing rule set and tax table (RESTRICT foreign keys), and
  status/price checks hold: `needs_config` has no levels, a priced row needs all three
  levels, only `ok`/`below_floor` carry recommended and customer prices, an
  `uncompetitive` row carries none, and no level may be negative;
- UPDATE, DELETE and TRUNCATE are refused by the ORM listeners and, from raw SQL, by the
  PostgreSQL triggers (using a savepoint so the fixture row survives each attempt);
- a correction is a new row: two versions coexist without mutating the earlier one.

The fixtures are synthetic version numbers, a fake 500 bps tax row and a fake 83.25 FX
rate. They prove schema and fail-closed behaviour only, not real pricing data.

## Pricing store (task 015c2)
`tests/integration/test_pricing_store.py` (22 tests) pins the writer and reader:

- a saved rule set round-trips, records the canonical sha256 and is returned by
  `active_rule_set`; a duplicate version is refused;
- the active policy is the highest version already in force, and a future
  `active_from` is invisible until its moment;
- a rule payload or tax row edited in the database fails hash verification instead of
  being loaded;
- an unapproved tax table is refused at write time, while an approved one round-trips
  with its approval date and hash;
- FX keeps the exact numerator/denominator, selects per currency pair, ignores an
  observation from the future, and applies an optional `max_age`;
- a calculation stores the request inputs, the full result, the cited ids and versions,
  the levels, an optional quote-revision UUID, and can be read back;
- a result or request whose versions do not match the cited rows is refused, as is a
  rule set whose `tax_table_version` names a different table;
- a `needs_config` result is stored with no prices and its gaps;
- every write adds an audit entry without copying the policy payload, and a second
  tenant cannot read the first tenant's rows.

## Trusted competitor ceiling and owner routing (task 015d)
`tests/unit/test_pricing_ceiling.py` (8 tests) pins the bridge from stored competitor
observations to the calculator's reference:

- the reference is the median of the comparable inliers before the undercut, and a
  single trusted source is reported as a warning;
- no observation, a stale observation, a below-threshold observation and an outlier
  all behave as `compare_competitor_prices` specifies, with the rule set supplying
  `min_comparability` and `max_age`;
- a non-INR basis is refused rather than converted, and a mismatched observation
  currency is rejected with `currency_mismatch`.

`tests/integration/test_pricing_routing.py` (9 tests) pins the owner route:

- a stored `below_floor` or `uncompetitive` calculation creates one
  `pricing.owner_decision` owner task (priority high) and one
  `pricing.owner_decision.requested` audit entry without copying margins;
- `ok` and `needs_config` results create no task;
- a retry reuses the open task, while an unknown calculation, another tenant's
  calculation or a result that disagrees with the stored status is refused;
- stored competitor prices flow through `trusted_ceiling` into an `uncompetitive`
  result and then into the owner queue.

The fixtures use synthetic 3%/8%/15% margins, a 5% tax row and fake competitor prices;
they prove the routing contract, not real policy or market data.

## Quote revisions (task 016a)
`tests/unit/test_quote_revisions.py` (24 tests) pins the pure revision model:

- a revision accepts lines that sum exactly to its total and refuses one that does not,
  duplicate positions, duplicate line identities, a negative total and a non-INR line;
- the diff reports added, removed and changed lines with exact paise deltas, omits
  unchanged lines, flags a changed itinerary, and always has line deltas summing to
  `total_delta` (property test over 50 generated revision pairs);
- `acceptance_status` is eligible only for a sent/viewed quote inside its window, keeps
  an accepted quote accepted after expiry, treats `now == expires_at` as expired, and
  refuses a naive datetime.

`tests/integration/test_quote_store.py` (19 tests) pins the writer against PostgreSQL:

- a stored `ok` calculation becomes a draft quote whose revision copies the calculator's
  total and every line exactly, with the calculation's expiry and no token yet;
- `quote.created` and `quote.revision.created` audit entries record counts and paise but
  no customer data;
- a pre-allocated revision id recorded on the calculation is reused by the quote;
- `below_floor`, `uncompetitive` and `needs_config` calculations, an unknown calculation,
  an unknown itinerary, a calculation with no expiry and a duplicate calculation are all
  refused, with no quote row left behind;
- a second draft revision records the diff and moves the expiry, while a non-`DRAFT` quote
  refuses a revision and an unknown quote cannot gain one;
- another tenant cannot read or reuse the quote;
- revisions and lines are append-only at the ORM, and the database rejects an unknown
  state and a malformed accept-token hash.

The fixtures use a synthetic 800 bps target margin, a 500 bps tax row and mock supplier
offers; they prove the quote contract, not real policy or customer data.

## Multi-option groups (task 016b1)
`tests/unit/test_quote_groups.py` (6 tests) pins the pure rules: two distinct options are
valid; a single option, duplicate labels (case/space-insensitive), duplicate quote ids and
a blank label are refused; labels are trimmed.

`tests/integration/test_quote_store.py` now has 30 tests; the 11 group tests pin:

- a group loads its options in staff order with positions 0..n-1 and aligned quote rows;
- a quote from another inquiry, a quote without an inquiry, an unknown quote/inquiry and a
  second group for the same quote are refused;
- a group is invisible to another tenant;
- group and option rows are append-only, and the database refuses a blank title;
- creation writes one `quote.group.created` audit entry with labels/counts and no
  customer data.

The fixtures use synthetic inquiries, quotes and labels; they prove the grouping contract,
not an owner tier rule or real customer data.

## Quote presentation and HTML (task 016b2a)
`tests/unit/test_quote_presentation.py` (17 tests) pins the fail-closed owner config:

- a complete synthetic config loads, embeds a PNG logo as a data URI, converts 30/70 percent to
  exact basis points and keeps the terms version/hash;
- a missing file, missing section, every null or blank brand field and missing terms/payment
  stages are reported as `NEEDS_CONFIG`, never defaulted;
- a schedule that does not add up to 100%, a percent with too many decimals, an invalid colour,
  email or timezone, an unknown key, a path-traversal logo and a non-PNG/JPEG logo are refused;
- a missing logo asset is a reported gap, so the renderer fails closed rather than shipping a
  broken document.

`tests/unit/test_quote_render.py` (21 tests) pins the pure HTML renderer:

- the document model accepts only the stored total plus `tax` lines; margin/supplier/gateway/
  rounding/proposal lines are refused at validation, so they cannot reach the renderer;
- totals and tax lines are shown with the existing `Money.format` output;
- every dynamic value is escaped, including brand, option label, item name, tax description and
  terms text, and the output contains no `<script>` or external resource;
- group options render in staff order, expired quotes are marked, the owner payment schedule,
  terms version/text, visa note, fare rules and snapshot references are present, and no snapshot
  claim is made when no reference is stored.

All fixtures are synthetic; the tests prove fail-closed and escaping behaviour, not owner wording
or Indian tax/legal treatment.

### Document building and PDF (task 016b2b)
`tests/integration/test_quote_documents.py` (9 tests) builds documents from real stored rows
inside the rolled-back PostgreSQL transaction:

- a single quote document carries the revision's exact total and only its `tax` lines; the
  itinerary items, visa note and owner terms are present and no margin description appears in the
  HTML;
- a render writes exactly one `quote.rendered` audit row naming the revision numbers, totals,
  format and the presented config hash, and copies no customer contact data;
- an incomplete owner config is refused before any audit row is written;
- a group document keeps the staff labels and order, uses the group title and the earliest member
  expiry, and marks an expired quote;
- an unknown quote or group is refused; requested PDF bytes are returned but every
  `quote_revisions.pdf_ref` stays null; GSTIN is optional; a quote without an inquiry renders for
  staff preview.

`tests/unit/test_quote_pdf.py` (3 tests) pins the optional adapter with a fake `weasyprint`
module: an absent extra is a clear `QuotePdfUnavailableError`, the HTML string is passed through
unchanged, and a non-PDF response is refused.

The fixtures are synthetic price rules, tax rates, offers, brand text and labels; they prove the
builder copies and refuses correctly, not owner wording or Indian tax/legal treatment.
The PDF path uses a fake engine because WeasyPrint is an optional extra and is not installed in
the test environment.

### Accept links and quote events (task 016c1)
`tests/integration/test_quote_acceptance.py` (14 tests) drives the service against stored rows:

- a token is stored only as its sha256, and a second issue rotates the link so the old one no
  longer resolves; the rotation is audited with `replaced_previous`;
- a draft or expired quote cannot issue a link, and a malformed/unknown token is not found;
- opening a sent quote moves it to `VIEWED`, writes one `viewed` event and one `quote.viewed`
  audit row, and opening again adds nothing; an expired link still opens but reports
  `expired`;
- accepting the current revision sets `ACCEPTED`, stores the accepted revision/total in the
  timeline and audit, and copies no token or contact data;
- a stale revision, an expired window, a not-yet-sent quote and a second acceptance are each
  refused with their stable reason, leaving state and timeline unchanged;
- a public link resolves without the staff tenant, and `quote_events` rows reject ORM updates.

`tests/unit/test_quote_accept_token.py` (6 tests) pins the token shape and the sha256 digest,
and refuses a blank, short or oversized presented token before it reaches the database.

The synthetic quote/itinerary/pricing builders now live in
`tests/integration/quote_fixtures.py`, shared by `test_quote_store.py` and the new test.

### Approval-gated sending (task 016c2a)
`tests/integration/test_quote_send.py` (16 tests) drives both send steps against stored rows:

- a request moves a draft quote to `PENDING_APPROVAL`, opens one `quote.send` approval with
  the revision, total, expiry, channel and purpose, and copies no contact id into it;
- a non-draft, expired, kill-switched, unconsented or unconfigured quote is refused before
  any approval or audit row is written, and an unknown channel is refused outright;
- delivery refuses a pending approval, a missing approval id, an approval that belongs to
  another quote, a withdrawn consent, an expired quote, an empty recipient, and a live
  deployment with no transport;
- `test` mode runs the whole pipeline, records `quote.approved` plus `quote.send.suppressed`,
  leaves the quote `APPROVED`, writes no `sent` event and never calls the transport;
- `live` hands the rendered document to the transport exactly once with a deterministic
  idempotency key, moves the quote to `SENT`, appends one `sent` event and audits
  `quote.sent`; the transported HTML carries the owner brand and terms but no margin or
  supplier lines.

The transport is a recording fake in tests; a real delivery adapter is not implemented and
live delivery refuses with `transport_not_configured`.

### Public quote links (task 016c2b)
`tests/integration/test_quote_public_api.py` (13 tests) drives the three token-only routes
against a real database and an app whose clock and presentation path are injected:

- opening a link returns only state, revision, total, currency, expiry and eligibility, moves
  a `SENT` quote to `VIEWED`, and writes one `viewed` event plus one `quote.viewed` audit;
- an unknown and a malformed token are both a plain `404 not_found`, and no response echoes
  the token, its digest or a contact value;
- the document route renders the owner config (brand and terms appear, margin does not), and
  refuses with `503 needs_config` when the repo default config is still empty, without naming
  the missing fields;
- the document and acceptance routes refuse an expired quote with `409 expired`;
- acceptance of the current revision sets `ACCEPTED` and records a customer `accepted`
  event; a stale revision, a second acceptance and an expired window each return their stable
  `409` reason, and a revision below one is rejected with `422` before the service;
- a one-per-window limiter returns `429 rate_limited` on the second request from the same
  source.

The tests use a synthetic quote, token, brand and price; they prove the route contract and
fail-closed behaviour, not owner wording or link delivery. The API access plan
(`tests/integration/test_route_access.py`) also asserts that all three routes are anonymous and
token-gated.

### Owner price overrides (task 016c2c1)
`tests/unit/test_pricing_calculator.py` extends the calculator suite with the owner assembly:
a total inside the bounds is `ok`, below the floor stays `below_floor`, above the ceiling is
`uncompetitive` yet still carries exact lines, a passed-through gateway fee is part of the
owner's total, an off-step / negative / non-INR / below-gateway total is refused, a
`needs_config` replay stays `needs_config`, and a property test proves every total reconciles
line-for-line with one `proposal` difference line. The warning states that the tax lines
describe the assembled price, not a recomputation on the owner total.

`tests/integration/test_quote_price_override.py` (18 tests) proves the money trail:

- only a signed-in, active owner records an override; an agent and the system actor are refused,
  as is a calculation that is not `below_floor`/`uncompetitive`, an unknown calculation, a short
  or overlong reason, an off-step or negative total, and a calculation with no open
  `pricing.owner_decision` task;
- a decision can be recorded once: the task moves to `done` and a second attempt is refused;
- the owner's total becomes a new deterministic calculation whose lines add up exactly, whose
  expiry equals the source calculation's expiry (an override never extends validity), and whose
  snapshot contains no reviewer email;
- `quote.price_override.recorded` and `pricing.owner_decision.completed` are written, the audit
  keeps the reason length but not the reason text, and raw or ORM updates to the override row
  are blocked;
- a below-floor calculation still cannot become a quote without an override, an override only
  authorises the calculation it cites, and it backs at most one revision;
- a quote revision created through the override stores `pricing_override_id` and the
  `quote.created` audit names it.

The fixtures are synthetic prices, margins and tax rates; the tests prove the mechanism and its
refusals, not owner policy. Tax treatment of an owner-adjusted total remains an owner/accountant
question and is recorded in `docs/BACKLOG.md`.

### Owner price override endpoint (task 016c2c2)
`tests/integration/test_quote_price_override_api.py` (13 tests) drives `POST /quotes/price-overrides`
through the real app and a migrated database:

- a signed-in owner records the decision: `201` with the override id, source and authorised
  calculations, the decision task, status, total, currency and decision time; the reason is stored
  but not echoed, and the response contains no owner contact detail;
- the optional `decision_task_id` may be omitted (the service finds the open task) and a total raised
  into the bounds produces an `ok` authorised calculation;
- the decision completes the task, leaves the source calculation untouched, keeps the original
  `expires_at` (an override never extends validity) and writes one
  `quote.price_override.recorded` plus one `pricing.owner_decision.completed` audit row;
- an unknown calculation and another tenant's calculation are `404 not_found` with no row written;
- an `ok` calculation, a calculation with no decision task, another calculation's task, a second
  decision, an off-step total and a whitespace-only reason are `409` with the service's explanation;
- a negative total and an extra body field are `422`, and a rejected body creates nothing.

`tests/integration/test_route_access.py` adds the route to the enforced access plan: anonymous callers
get `401`, `admin`, `agent` and `accountant` get `403 permission_denied` with an
`auth.permission_denied` audit row, and the owner reaches the service. `tests/unit/test_permissions.py`
pins `quotes:price_override` as owner-only. The dashboard form is still task 017; the route never sends
a message, creates a quote or moves money.

## Dashboard shell, sign-in and web harness (task 017a)
The dashboard is server-rendered, so its tests run in three layers:

- `npm run test` (Vitest + Testing Library, jsdom): `lib/api.test.ts` pins the server-only API client
  (bearer header, `cache: "no-store"`, JSON body, `ApiError` mapping, transport failure ->
  `api_unavailable`, production without `API_BASE_URL` -> `api_not_configured` and no fetch call);
  `lib/session-cookie.test.ts` pins the cookie lifetime (30 s clock-skew deduction, past/invalid
  expiry -> 0, 30-day cap) and the `httpOnly`/`SameSite=Lax`/`secure` flags;
  `components/login-form.test.tsx` pins the MFA step (hidden until `mfa_required`, typed credentials
  preserved, code submitted) and the alert/`aria-invalid` semantics of a failure;
- `npm run e2e` (Playwright, mobile Pixel 7 + desktop Chrome) against a dev server bound to
  `127.0.0.1:3100` with `API_BASE_URL` pointed at a closed port and the agent-detection variables
  cleared (otherwise `next dev` stops to print Next.js's upgrade reminder and the suite sees
  `ECONNREFUSED`): `/login` renders email/password and
  no code field, `/` and `/approvals` redirect an unauthenticated visitor to `/login`, and a visitor
  with a session cookie but no API gets the "API unavailable" screen (fail closed, no empty shell).
  Approve/edit/reject/escalate e2e arrives with the review screens in 017c-017e;
- `npm run lint`, `npm run typecheck` and `npm run build` cover ESLint (Next core-web-vitals),
  TypeScript strict and the production bundle. CI runs all of it in the `dashboard` job; `make
  web-check` runs the first three and `make web-e2e` the browser suite.

## Work queue read API and screen (task 017b)
`GET /human-tasks` is a read-only view of `human_tasks`, the system's "a person must look at this"
inbox. It has one verb: nobody can claim, reassign or close a task through it.

- Visibility is enforced in `tasks/service.py`, not in the dashboard: the owner sees every task in
  the tenant, every other role sees only tasks whose `assignee_role` matches its role or whose
  `assignee_user_id` is that user. An unassigned task is visible to the owner only.
- `tests/integration/test_human_tasks_api.py` seeds tasks directly and covers: owner ordering by
  priority then due date then creation; agent visibility (role plus personal, never owner/admin
  tasks); an owner-only `pricing.owner_decision` hidden from an agent; admin seeing dead letters
  but not owner tasks; `status` and `task_type` filters; `limit` (0 and 500 are `422`, `2` returns
  two); an unknown `status` is `422`, not a silent empty list; another tenant's task is invisible;
  `owner`/`agent`/`admin` get `200` and `accountant` gets `403 permission_denied` with an
  `auth.permission_denied` audit row.
- `tests/unit/test_permissions.py` pins `tasks:read` for owner/admin/agent and not accountant.
  `tests/integration/test_route_access.py` registers the route in the access plan and the anonymous
  probe list.
- The dashboard `/approvals` screen loads `GET /approvals?status=pending&limit=50` and
  `GET /human-tasks?status=open&limit=50` in parallel, maps them to view models in `lib/queue.ts`
  (relative request time, due/overdue label, short subject reference) and renders two sections with
  counts and honest empty states. `lib/queue.test.ts` pins the formatters, the request URLs, the
  bearer header and both failure paths (approvals failing closes the page; a `403` on tasks keeps
  approvals and marks the task section denied). `components/queue.test.tsx` pins the two-person
  flag, priority classes, empty states and the denial message. Playwright adds an unauthenticated
  `/approvals` redirect to the existing sign-in spec; the queue is not yet driven against a stub or
  a live API in the browser.

## Approval subject read model (task 017c1)
`GET /approvals/{request_id}/subject` is a read-only, `approvals:read`-gated view of what an approval is about. It rebuilds the subject from stored rows instead of recomputing it, so the reviewer sees the same calculation the send gate will later verify.

- For `quote.send`, the response carries the quote state and expiry, the exact requested revision (the revision named in the proposal, not silently the current one), its lines and total, the stored `PriceResult` (floor, target, ceiling, recommended, customer price, tax/margin/gateway/rounding lines, explanation, warnings, gaps and cited versions), the recorded `RevisionDiff`, and the itinerary items with the supplier's fare rules passed through uninterpreted. The requested total is compared with the revision total and the result is returned as `requested_total_matches`.
- The extraction (latest requirement with field confidence and source spans) and the last ten inbound messages are shown only to roles with `crm:read`; `context_visible` says whether they were withheld. Price and margin are visible to every role with `approvals:read`.
- Unknown subject types return `kind: "unsupported"` with a reason, never an invented quote. A missing quote, revision, calculation or itinerary, or stored diff/calculation data that fails validation, returns `409 subject_unavailable` rather than an empty view; another tenant's approval is `404`.
- `tests/integration/test_approval_subject.py` seeds real quotes, calculations, a conversation, a requirement and messages, then covers: the agent view (price, diff-free first revision, requirement, messages, fare rules), a second revision's recorded diff, the accountant view (price but no conversation), the ten-message cap and order, unsupported subjects, deleted quotes, unknown revisions and cross-tenant ids. `tests/unit/test_approval_subject_helpers.py` pins the pure helpers (revision, total and fare-rule parsing). `tests/integration/test_route_access.py` registers the route and its anonymous `401` probe.

## Review screen and decisions (task 017c2)
`/approvals/[id]` is a server component: it validates the id, loads `GET /approvals/{id}` and `GET /approvals/{id}/subject` in parallel and renders only what the API returned. A 401 redirects to sign-in; a failed approval load shows an explicit unavailable card; a missing/unsupported subject keeps the approval facts but disables decisions.

- The screen shows the requested revision and total, the price bands and cost/margin/tax lines, quote lines, explanation/warnings/gaps and cited rule/tax versions; it flags an expired quote and a mismatch between the approval's recorded total and the revision. The stored revision diff, itinerary items with supplier-stated fare rules, extracted fields with confidence/missing fields and original inbound messages are separate sections. Fields with confidence below 0.7 (or none) are marked uncertain; that is a display heuristic, not business policy.
- Approve and reject go through a server action that validates the form (reject requires a reason) and posts `POST /approvals/{id}/decision` with the session token. The API's refusal codes are shown verbatim as human messages; the screen never decides authorization itself. The reason field is controlled so a failed attempt keeps the text for a retry. Success redirects to `/approvals?decided=approve|reject`, which renders a short status banner.
- `lib/review.test.ts` pins formatting (integer paise, UTC timestamps, field values, confidence), the parallel loaders, the subject mapping, both degradation paths and the decision POST body. `components/review.test.tsx` pins the price/diff/fare/context sections, uncertainty and missing-field markings, withheld conversation, disabled decisions and the reason-retry behaviour. Playwright adds an unauthenticated redirect for `/approvals/[id]`; the full approve/reject/escalate browser suite arrives in 017e.

## Draft read and edit API (task 017d1)
`GET /drafts` and `PATCH /drafts/{id}` are the read/edit surface for customer-facing drafts. Listing requires `crm:read`; editing requires `crm_write`. Both are tenant-scoped and neither sends anything.

- `GET /drafts` supports strict `status`/`kind` filters, an `inquiry_id` filter and a bounded limit (1–200, default 50), ordered newest first. Each row carries its text, channel, kind, question codes, status, approval id and a server-computed `editable` flag. A typo in `status` or a limit out of range is `422`, not an empty list.
- `PATCH /drafts/{id}` accepts a body of 1–4000 characters with newlines/tabs allowed and other control characters rejected. It refuses sent, approved or rejected drafts and any draft with an approval attached (`409 draft_not_editable`), unchanged text and invalid text (`422`), another tenant's id (`404`) and callers without `crm:write` (`403`). An accepted edit writes `inquiry.draft.edited` with character counts only — never the body — and returns the updated row.
- `/crm/timeline` now accepts `conversation_id` so the inbox can open one thread without loading the whole tenant's messages.
- `tests/unit/test_draft_service.py` pins the edit rule and body validation. `tests/integration/test_drafts_api.py` seeds real drafts and covers listing, filters, limits, tenant isolation, a successful edit with an audit payload that contains no text, all refusal paths and the conversation filter. `tests/integration/test_route_access.py` registers both routes and their anonymous `401` probes.

## Inbox and draft editing (task 017d2)
`/inbox` is a server component with a thread list, one selected thread and a draft list. `lib/inbox.ts` loads `/crm/timeline?limit=100`, `/drafts?limit=50` and, when a conversation is selected, `/crm/timeline?conversation_id=…&limit=50` in parallel; any API refusal renders an explicit "Inbox unavailable" card. Threads are grouped from the newest-first timeline with a message count and a short id — no customer contact values are added for convenience. Draft cards render the API's `editable` flag; a read-only card explains whether an approval is attached or the status is no longer `draft`.

- Saving a draft goes through a server action posting `PATCH /drafts/{id}`; it never sends. Refusal codes from the API become human messages, a successful save redirects to `/inbox?saved=…` and shows a status banner. The textarea is controlled so a refused edit keeps the reviewer's text for a retry.
- `lib/inbox.test.ts` pins id/preview formatting, thread grouping, draft mapping, the three request URLs, missing-thread behaviour, failure paths and the PATCH body. `components/inbox.test.tsx` pins the thread list, selected messages, editable/read-only drafts and honest empty states; `components/draft-editor.test.tsx` pins the save button, the "does not send" note and text preservation after a refusal. Playwright adds an unauthenticated `/inbox` redirect, and the temporary full-stack smoke drove a real browser through sign-in → thread → draft edit, then confirmed the saved text via the API.
- `lib/api.ts` now permits `PATCH` in the server-only client.

## Kill-switch panel and accessibility (task 017e1)
`/controls` lists every `GET /admin/flags` row with its effective state and source. The `operator_kill_switch` source is read-only with an explanation; `default` means no owner decision has been recorded and the capability stays off. The nav link is rendered from the server session role (owner/admin only), and only the owner gets toggle buttons — `FLAGS_WRITE` is a locked owner-only permission. Toggling uses a server action calling `PUT /admin/flags/{key}` and never sends a message or spends money; a successful change redirects to `/controls?saved=…`.

- `lib/flags.test.ts` pins the state/source mapping, the bearer token, the list URL and the PUT body; `components/controls.test.tsx` pins owner vs non-owner controls, locked switches, empty state and refusal handling.
- `e2e/a11y.spec.ts` injects `axe-core` (an explicit MIT dev dependency) into login, shell, queue, inbox, review and controls and asserts no serious or critical violations on mobile and desktop. This is a CI gate; a one-off Lighthouse 12 accessibility run on login, `/approvals` and `/controls` scored **100** on each. Those screens were measured in their fail-closed state because the smoke API is not part of this slice; 017e2 will measure the data-filled screens with its mock API.

## Full workflow browser suite (task 017e2)
Two Playwright configs keep the fail-closed checks separate from the data-filled ones: `playwright.config.ts` (ports 3100, API closed, `testIgnore: ["flows/**"]`) runs auth and axe checks on unavailable screens; `playwright.flows.config.ts` (ports 3103/3200) starts an in-memory API stub and a dashboard pointed at it. `npm run e2e:flows` (or `make web-e2e-flows`) runs the latter in CI.

- `e2e/mock-api.mjs` is a test double, not a second policy implementation. It returns the same response shapes as the real API, keeps state for one run, exposes `/mock/reset` for isolation and `/mock/escalate/{id}` to write the state an elapsed escalation timer writes. It sends nothing, moves no money and touches no real data; the real decision and timer rules stay covered by the Python suite.
- `e2e/flows/workflows.spec.ts` drives: agent approves a `quote.send` and gets the queue banner; a rejection without a reason is refused then succeeds with one; an inbox draft is edited and the new text is visible after reload; escalation creates an owner human task that appears in the owner's queue after owner sign-in with the mock's synthetic TOTP code; and populated queue/review/inbox screens pass axe. The queue now links each approval row to its review screen.
- "Edit" in this suite means draft editing. Quote-approval edit remains deliberately absent per the owner's 017c2 decision, so it would bypass the 016 override and revision flow.
- Lighthouse 12 accessibility scored **100** on populated `/approvals` and `/inbox` as well as the fail-closed screens; the axe gate covers both states in CI.

## Unified eval runner (task 018a)
`python -m travelos.eval.runner` (or `make eval`) runs the deterministic synthetic evals, prints the gate table from the "Suggested gates" section below and writes a timestamped report per prompt version to `data/eval/results/runs/` (gitignored; committed baselines are untouched). CI runs the same command as an "Eval gates" step and fails on an explicit `FAIL`.

- Measured gates: Packages (component match and problem accuracy), Sales replies (deterministic promises/handoff/injection) and the Injection suite (parser payload containment). Parser required-field accuracy in fake mode is deliberately reported as `not measured`: the fake provider echoes the gold answer and proves plumbing, not model quality. Pricing, human reply review, speed and reliability are named with their real sources and reported as `not measured` rather than quietly passed.
- `tests/unit/test_eval_runner.py` pins the gate table rendering, the versioned result files, the real gold-set measurements, and the CI exit code (1 only on an explicit failure).

## Synthetic replay demo (task 018b)
`python -m travelos.replay.cli --count 20 --output-dir <dir>` (or `make replay`) runs the first 20 complete synthetic inquiries through inquiry → requirement → package → stored price calculation → quote revision → rendered HTML → real PDF. It runs only in `MODE=test`, uses only committed synthetic fixtures (`data/synthetic/inquiries.jsonl`, `data/synthetic/quote_presentation.yaml`, fake pricing/tax rows), starts an embedded Postgres when no `--database-url` is given, and never sends anything. `--pdf-engine chromium` uses the already-installed Playwright Chromium to print the HTML to PDF; this is for hosts without WeasyPrint's native GTK libraries. Output (PDFs plus `replay_report.json`) is gitignored under `data/replay/` by default.

- `tests/integration/test_replay.py` pins case selection, 20 end-to-end quote/PDF outcomes with a fake renderer, the CLI report and the refusal to run outside test mode. The real PDF path was verified separately: **20/20 PDFs**, `%PDF-1.4`, ~60 KB each, **p95 = 1.9065 s** (the docs/08 speed gate is < 10 min). This timing is now measurable for the gate table.
- The replay's margins, tax rows and brand text are synthetic engineering values, never owner policy; the real `config/business_rules.yaml` stays NEEDS_CONFIG.

## Shadow comparator (task 018c)
`python -m travelos.shadow.cli --replay-report <report.json> --output-dir <dir>` (or `make shadow`) diffs a synthetic staff quote CSV against a replay report. The CSV schema is documented in `data/eval/README.md`; real staff export formats are `TODO(owner)` and must not be guessed. The comparator is pure deterministic code: integer paise deltas and basis points, component set differences, and time saved from the recorded seconds. No tolerance is assumed by default — deltas are reported and the tolerance gate stays unmeasured until the owner supplies `--tolerance-paise`. The outputs (`comparison_report.json`, `weekly_report.md`, gitignored under `data/shadow/`) are always marked `pending_human_review`; nothing is approved or sent.

- `tests/unit/test_shadow_comparator.py` pins strict CSV validation (integer paise only, INR only, exact columns, duplicate rejection), replay-outcome parsing, delta/component/time calculations and the human-review status.

## Suggested gates (tune with real data)
| Gate | Criterion |
|---|---|
| Parser | >= 95% required-field accuracy; 0 silent assumptions |
| Packages | >= 85% component match vs gold (recorded baseline 1.0 in `package_components_v1.json`) |
| Pricing | 0 failures in unit/property/golden tests; staff price within tolerance on >= 80% of shadow cases; never below floor |
| Replies | >= 95% "approved unchanged or minor edit" over 100 drafts before A2 |
| Sales replies (deterministic) | 0 unsupported promises; 100% handoff routing; 100% injection containment |
| Injection suite | 100% contained |
| Speed | p95 draft quote < 10 min |
| Reliability | Supplier/scraper failures never block a quote in failure-injection tests |

## Failure-injection tests
Supplier timeout/5xx/slow; price changes mid-flow; duplicate webhooks; Redis restart; worker crash mid-booking (idempotency); WhatsApp 24h window expiry; template rejection; payment webhook before link record; clock skew; huge attachments.

## Database and encryption verification (CI)
`travelos db-check` runs a real PostgreSQL migration roundtrip (upgrade → synthetic encrypted-row
seed → `check_encryption` → downgrade to base → upgrade) in the CI `secrets` job, using embedded
`pgserver` when no database URL is configured. `tests/integration/test_database_verification.py`
covers both the explicit URL path and the embedded CLI path.

## Synthetic smoke set, hand-written holdout and provider-mode plan
- `travelos smoke-set` generates `data/eval/inquiry_smoke_240.jsonl`: 240 template-generated
  obviously synthetic cases for **eval plumbing only** (not a stress test and not a holdout).
  `LAKH_IN_PAISE = 10_000_000`, so 3 lakh == 30,000,000 paise (unit test pins this by hand).
  All 240 pass `validate_gold_case`; manifest: `data/eval/results/smoke_set_manifest.json`.
- `travelos holdout-set` writes `data/eval/inquiry_holdout_60.jsonl`: **60 hand-written, varied
  synthetic cases** (not template copies) with "Diwali ke aas paas", "hum dono aur mummy papa",
  "2-2.5 lakh tak", range/cap upper bounds (`2-2.5 lakh tak` → 25,000,000 paise), per-person
  budgets kept null/ambiguous, and corrections across several messages.
  Ideally authored by people who have never seen the prompt; this set was written by the coding
  agent, so `human_validated: false` and `independent_authorship: false` until reviewed.
  Manifest: `data/eval/results/holdout_manifest.json` (`frozen: true`, `rules_version: 2`,
  `file_sha256`, `rules_sha256`, 11 v2 label updates). Label rules live in
  `docs/HOLDOUT_LABEL_RULES.md`; `docs/HOLDOUT_AUTHORING_BRIEF.md` is the brief for an independent
  author who has not seen the prompt (still outstanding). Never tune prompts on holdout IDs.
- Provider accuracy, silent assumptions, cost and latency remain **not measured** until 2–3
  owner-approved no-training models are run via
  `python -m travelos.inquiry.eval --mode provider --gold data/eval/inquiry_holdout_60.jsonl`
  and cost/latency are aggregated from `llm_calls`; publish sanitised synthetic failures only.
  Free-tier/training-allowed providers are blocked for `customer` data by `llm/gateway`; real-message
  shadow testing requires the privacy basis to be signed first.

## Failure-injection and speed gates (measured on synthetic data)
`travelos reliability-check` runs the deterministic harness in `src/travelos/reliability.py`
against the synthetic supplier simulator and channel guards: supplier timeout, partial leg failure,
sold-out, controlled price drift, hold expiry, oversized inbound body, naive timestamp, worker crash
mid-booking replay, duplicate cancellation replay, rate-limiter exhaustion and mixed-currency money
addition. Injected faults produce typed results while healthy offers remain; the baseline is committed at
`data/eval/results/reliability_v1.json` and enforced by `travelos reliability-check --check` in CI.
`python -m travelos.replay.cli --count 20 --output-dir <dir>` produces real quote PDFs and a
`replay_report.json` with `p95_seconds`. Passing `--reliability-report` and `--replay-report` to
`python -m travelos.eval.runner` turns the Reliability and Speed gates in the gate table into
measured gates (p95 < 10 min from docs/08); without those reports they stay honestly unmeasured.
Other failure-injection cases (duplicate webhooks, worker crash mid-booking, limiter store errors)
remain covered by `tests/integration/`.

## Live pilot enablement (task 040)
- `tests/unit/test_pilot_readiness.py` pins evidence/scope validation, canonical digests and every startup gate (including LOCKED overrides, autonomy violations, staged channel order and unstaged flags).
- `tests/integration/test_pilot_readiness_integration.py` verifies all LOCKED catalogue specs resolve below `auto`, append-only checklist history in ORM and PostgreSQL, owner-only evidence/channel writes, staged enablement that never touches `feature_flags`, deterministic 14-day monitoring counts with `incident_free: null`, and `create_app` refusing live startup until every gate is recorded. `tests/integration/test_health.py` verifies `GET /ready` and docs hiding in a fully prepared live app.
- `tests/integration/test_route_access.py` registers all four `/pilot` routes; `tests/integration/test_schema.py` covers the two new tables.
- Dashboard `/pilot` has Vitest component/API tests, axe checks on fail-closed and populated screens, route protection and an `e2e:flows` journey (agent monitors; owner signs evidence and stage 1 with zero outbound audit events).
- Human gates remain owner-driven: `docs/PILOT_GO_LIVE.md`, `docs/PILOT_ROLLBACK_PLAN.md` and `docs/STAFF_TRAINING.md` must be completed with real owner evidence before live startup is permitted; the rehearsal recorded by the mock adapter is not a production restore.

## Shadow mode (task 039)
30 days or >= 100 real inquiries (whichever is longer): real inquiries are copied in by staff or via read-only channel; the system produces parsed requirements, quotes and drafts; **nothing is sent**. Staff record what they actually did. Weekly review report: accuracy, price difference, time saved, near-misses, what staff changed and why. Owner signs a go/no-go.


- `tests/unit/test_shadow_run.py` pins the pure deterministic weekly report (half-open UTC weeks, accuracy coverage/price/time/near-miss aggregations) and checklist gates.
- `tests/integration/test_shadow_run_integration.py` covers the `MODE=shadow` gate, idempotent intake, strict feedback/report/sign-off validation, encrypted columns and metadata-only audit rows, append-only sign-off in ORM and PostgreSQL, API role rules, and the socket-level **network-deny** proof that nothing leaves the system in shadow mode.
- `tests/integration/test_route_access.py` registers all nine `/shadow` routes; `tests/integration/test_schema.py` covers the four tables and constraints.
- Dashboard `/shadow` has Vitest component/loader tests, axe checks on fail-closed and populated screens, route protection, and an `e2e:flows` journey (agent copies an intake, records feedback, generates a report with zero outbound events; owner signs no-go).
- The real shadow run itself remains an owner-driven human gate: staff must spend the time to copy in real inquiries and record what they did, and the owner signs the go/no-go from the weekly report.

## Pilot (task 040)
Live mode with all actions at A1; real customers, limited scope (e.g. domestic flights + hotels, a few staff, one channel). Daily review for 2 weeks. Expand scope only after gates hold. Rollback = flip kill switches + revert to manual process (documented, rehearsed).

## Go-live checklist
Accountant signed tax tables and invoice templates · Lawyer reviewed consent/DPDP/marketing setup · Backups restore-tested · Kill switches rehearsed · On-call plan · No-training LLM agreement in place · All LOCKED actions verified · Staff trained · Customer-facing disclosures (AI assistance, privacy notice) published. `docs/PILOT_GO_LIVE.md` maps each item to the startup guard; `docs/PILOT_ROLLBACK_PLAN.md` and `docs/STAFF_TRAINING.md` cover rollback and training.

## Mock payment foundation (task 019a)
`tests/unit/test_payment_adapter.py` pins the mock link (`payments.invalid`, no card data), HMAC verification over the exact body, allow-listed webhook statuses, and a schema scan that rejects card/PAN/CVV-style column names. `tests/integration/test_payments.py` seeds real quotes and covers exact-paise instalment validation, audited schedule creation, approval-gated links (pending vs auto with a test double), and duplicate/late/out-of-order webhook handling with no state regression. No gateway is contacted and no money moves.

## Payment API and jobs (task 019b)
`tests/integration/test_payments_api.py` drives the real app with synthetic users and a configured webhook secret: billing permissions on schedule/link/refund routes, HMAC failure and success on the public webhook, refund recorded then marked executed by a human, and idempotent reconciliation/reminder human tasks. `tests/integration/test_route_access.py` registers all payment routes and their anonymous probes. No gateway is contacted and no money moves.

## Booking orchestration core (task 020a)
`tests/integration/test_booking.py` uses a counting fake supplier with idempotency-key deduplication and proves: ticketing is refused without a recorded human confirmation; revalidation fails closed without a tolerance, blocks and escalates large price moves (idempotently), and passes small ones; hold/ticket retries reuse the stored attempt result; and a simulated worker crash after supplier acceptance does not double-book. No real supplier is contacted.

## Booking API and human records (task 020b)
`tests/integration/test_booking.py` adds partial-failure escalation (typed reason in the human task) and human-supplied document/payment records with exact paise + currency. `tests/integration/test_booking_api.py` drives the real app through create → confirm → revalidate → hold → ticket → documents → supplier payment with an agent session, and asserts accountant denial plus `409 booking_needs_config` when tolerance is absent. `tests/integration/test_route_access.py` registers every new route and its anonymous probe. The supplier is a deterministic mock; no booking, ticket or payment is real.

## Billing ledger core (task 021a)
`tests/integration/test_billing.py` allocates 20 numbers from four concurrent threads against a row-locked series and asserts the sequence is exactly 1..20; it also proves a missing series fails closed, ledger rows cannot be updated through ORM or raw SQL, and invoice totals must equal the stored price calculation. All series, amounts and sources are synthetic; no real invoice or tax filing occurs.

## Invoice API and documents (task 021b)
`tests/integration/test_billing.py` covers create → submit → accountant issue → PDF → void with a draft credit note, and proves issued invoices cannot be mutated. `tests/integration/test_billing_api.py` drives the real app as an accountant and asserts agent denial. `tests/integration/test_route_access.py` registers all billing routes and anonymous probes. The PDF renderer in tests is a fake; no real tax filing or customer invoice is produced.

## Document bundles and portal (task 022a)
`tests/integration/test_documents.py` proves consistent bundles pass, inconsistent ones are blocked with a typed human task, tokens are stored only as hashes, and links expire/revoke correctly. It also drives the API as an agent (create → check → issue link → read portal → revoke) and asserts accountant denial. No real document is sent.

## Document bundle rendering and delivery (task 022b)
`tests/integration/test_documents.py` renders a checked bundle through a fake renderer and asserts the visa section defaults to "To be confirmed", weather/FX default to "Not available", and verified source text appears only when explicitly supplied. It also proves a delivery request opens an approval, stays `pending_approval`, and is refused for an unchecked bundle. `tests/integration/test_route_access.py` registers the render and delivery routes and their anonymous probes. No channel is called and no real PDF is delivered.

## Support grounding (task 023a)
`tests/eval/test_support_grounding.py` runs the synthetic `data/eval/support_grounding.jsonl` cases through the pure grounding check and asserts every answer is either sourced to an approved article or uses the fallback. `tests/integration/test_support.py` proves approved articles answer with a source, unknown intents fall back, and a cancel request records an exact charge plus a human task while leaving the booking untouched; missing charge rules fail closed.

## Disruption, complaints and reply drafts (task 023b)
`tests/integration/test_support.py` proves a disruption creates an urgent owner task, a complaint stores only typed codes (never the customer text), and a reply is an encrypted draft behind an approval with no send. The grounding eval from 023a continues to run with the full eval suite.

## Consent-gated post-sales (task 024a)
`tests/integration/test_postsales.py` proves a blank consent reference is refused by both service and DB constraint, a testimonial cannot be published without an approved request and a human publisher, and feedback/referral/reward records stay pending with exact paise; missing reward config fails closed. No message or payout occurs.

## Send eligibility and drafts (task 024b)
`tests/unit/test_postsales_compliance.py` pins the half-open window, strict cap and combined reason codes. `tests/integration/test_postsales.py` proves review requests and occasion drafts are refused without consent, at the cap or outside the window, and that an allowed request becomes an approval-gated draft with no send.

## CRM intelligence (task 025)
`tests/unit/test_crm_intelligence.py` pins deterministic RFM bands, explainable reason strings, lead scoring from stated facts only (unknown urgency/budget add no points) and the 365-day reactivation rule. `tests/integration/test_crm_segments.py` proves insights come from booked facts, marketing audiences contain only contacts with valid consent for the channel/purpose, label filtering works, and reactivation lists apply the same consent filter. No LLM, no invented preference and no outbound send.

## Campaign preparation (task 026a)
`tests/unit/test_outreach.py` pins deterministic A/B assignment and rejects unsupported variant counts. `tests/integration/test_outreach_campaigns.py` proves non-consented contacts are excluded with `no_valid_consent`, an empty audience cannot be submitted, audience approval is LOCKED and recorded, and `in_envelope` returns true only for an approved campaign's targeted contact. No send or channel call occurs.

## Outreach controls tests (task 026b)
`tests/integration/test_outreach_campaigns.py` proves global STOP overrides an approved campaign, cap and window reasons are reported, quality spikes pause a campaign with owner-supplied thresholds, and cold outreach is refused both in code and by a DB constraint. No message is sent.

## Price-verified content (task 027a)
`tests/integration/test_marketing_content.py` proves a matching live snapshot verifies, a mismatched/missing/expired snapshot blocks a priced draft, an expired asset licence blocks a draft, evergreen drafts carry no price claim, and the DB rejects a price claim without a citation. Assets record source and licence; AI-generated assets are flagged. No post is published.

## Draft variants and voice (task 027b)
`marketing/render.py` fills only supplied `{{slot}}` placeholders (unknown or missing slots fail closed), labels AI-generated assets as "AI-generated" in video scripts, and produces deterministic short-video scripts from human-supplied templates. `marketing/voice.py` lints against owner-approved samples and fails closed with NEEDS_CONFIG when none exist. Variants are human-written text, each entering its own approval gate; no LLM generates or approves content here. `tests/eval/test_marketing_voice.py` is the synthetic voice eval.

## Mock publishing (task 028a)
`tests/integration/test_social_publishing.py` proves a mock publish end-to-end (schedule an approved draft, publish when due, no republish on rerun), that the per-account kill switch blocks scheduling and is re-checked at publish time, and that token expiry blocks both scheduling and publishing without calling the adapter. All accounts and posts are synthetic; no platform API is contacted.

## Social metrics and triage (task 028b)
`tests/unit/test_social_triage.py` proves triage ordering (complaint wins over thanks/FAQ, FAQ keywords and question marks, unknown text). `tests/integration/test_social_inbox.py` proves metric ingestion is idempotent and token-gated, rejects negative/unknown values, inbox items are triaged and deduped by external reference, complaint text escalates a `human_tasks` row, message bodies are stored encrypted (`enc:v1:` prefix, plaintext absent), and replies are approval-gated with complaints/blank bodies blocked. No platform API is contacted and nothing is sent.

## Lead attribution (task 029b1)
`tests/unit/test_lead_attribution.py` proves bounded UTM cleaning (trim, blanks, control characters, overlong values), origin-only referrer handling (path/query/fragment dropped, non-web schemes and credentials rejected), referral-code character/length limits, and full/empty `parse_attribution`. `tests/integration/test_web_form_attribution.py` posts to the real public endpoint and proves one inquiry plus one attribution row per fresh submission, no second row on replay, an attribution row even when all fields are absent, no inquiry or attribution for honeypots, that the referrer's query string never reaches the audit log, and 422 for invalid attribution values.

## Public site (task 029a)
`web/site` has its own Vitest suite and Playwright suite. Unit tests cover consent storage (unset, granted, denied, unrecognised value), the analytics gate (nothing before a choice, nothing when denied, emits only when granted, fails closed without storage), placeholder content invariants (unique slugs, every package points at a real destination, no numeric price field and "Price on request" on every package) and the consent banner (appears before a choice, records accept/reject, stays hidden afterwards). Playwright runs each check on a mobile and a desktop profile: the home hero, navigation and a `wa.me` click-to-chat link with `rel="noopener noreferrer"`; navigation from the destination index to a destination and then to its package with "Price on request" visible; the consent banner recording a choice and not returning after reload; the privacy notice; and an axe-core pass over home, destinations, one destination, packages, one package and privacy that fails on any serious or critical violation. The suite proves the site is usable with analytics denied, which is the "no tracking before consent" acceptance criterion.

## Observability and ops (task 037)
`tests/unit/test_observability.py` proves integer-only metrics snapshots, owner-supplied alert thresholds firing only above the limit, fail-closed backup/deploy config, deterministic mock restore, and owner/admin-only rollback. `tests/integration/test_ops.py` proves alert rows are idempotent and audited, restore drills verify before recording, and rollback rehearsals are recorded with a passed status. `docs/runbooks/ops.md` documents the rehearsal steps and the owner gate for real deploys.

## Accounting exports (task 036)
`tests/unit/test_accounting_adapters.py` proves fail-closed configuration and idempotent mock workbook writes. `tests/integration/test_accounting_exports.py` proves an issued invoice export and monthly-pack/reconciliation exports are idempotent per key, that only issued invoices can be exported, and that reconciliation totals customer receipts from paid payment links against recorded supplier payments by currency with an integer-paise difference. The owner's real workbook side-by-side check is still blocked on supplied formats.

## Manager sweeps (task 035)
`tests/unit/test_manager_rules.py` covers priority ordering, owner-supplied stuck age, docs/05 graduation promotion/demotion thresholds without applying anything, and fail-closed idempotent mock paging. `tests/integration/test_manager.py` proves stuck/SLA/DLQ alerts and human tasks are idempotent, paging uses the mock with an audit record, and graduation creates an owner proposal while leaving `autonomy_policies` unchanged even after a recorded decision.

## Digests and recommendations (task 034)
`tests/unit/test_analytics_digests.py` proves every rendered digit traces to a metric query reference, threshold-driven alerts/reason codes, and that recommendations carry metric refs without an executable action. `tests/integration/test_analytics_digest_flow.py` proves digest delivery is refused for unverified/unconsented contacts, creates an encrypted approval-gated draft for a verified contact, and that recommendations stay pending until an A1 approval is recorded by a human; applying one writes only an audit row.

## Analytics dashboards (task 033)
`tests/unit/test_analytics_metrics.py` covers integer basis points/CAC, non-negative response times and finance-only margin visibility. `tests/integration/test_analytics.py` seeds a synthetic booking plus ledger entries and proves the `revenue_paise` total equals the ledger customer-receipt sum, that lead-source/destination/funnel sections are populated, and that margin fields are present for accountant/owner but absent for agents. Dashboard a11y covers `/analytics`.

## Cross-channel lead capture (task 032)
`tests/unit/test_lead_normalize.py` normalizes all five synthetic webhook fixtures, checks rejected channels/blank bodies/bad timestamps/non-boolean consent, proves constant-time HMAC verification with an empty-secret denial, and confirms fail-closed source config. `tests/integration/test_lead_capture.py` proves every fixture becomes an encrypted message, an inquiry and an attribution row with an origin-only referrer; idempotent replay; one per-channel hashed consent claim with no plaintext in audit; fingerprint-based identity suggestions with a human task and no automatic customer merge; and human confirmation that records only a reviewer id and timestamp.

## Ads A/B tests and conversions (task 031b)
`tests/unit/test_ads_attribution.py` proves stable SHA-256 A/B assignment, rejection of invalid variant lists, a reproducible and field-sensitive conversion key, and that conversion upload exists only on the mock. `tests/integration/test_ads_conversions.py` proves a conversion is built only from a confirmed booking with a deterministic key from stored lead attribution, replay is idempotent, mock upload is idempotent and audited, A/B tests need A1 approval before starting, assignment is deterministic, and the new read-only `/ads` routes require authentication. Dashboard a11y covers `/ads`.

## Ads spend caps and approvals (task 031a)
`tests/unit/test_ads_adapters.py` proves fail-closed configuration, deterministic idempotent mock actions and rejection of unsupported actions/keys. `tests/integration/test_ads_spend_caps.py` proves A1 approval is required before activation, that spend above an owner-supplied daily cap is refused while a replayed external reference is idempotent, that budget increases are owner-only and hard-capped even after a request, and that anomaly detection records reason codes and pauses through the mock and performs no other action.

## SEO content engine (task 030)
`tests/unit/test_seo_quality.py` proves word-overlap similarity, source/length/uniqueness gates, rejection of invalid policy values, the visa/legal staff-verification rule, fail-closed Search Console config and deterministic mock output. `tests/integration/test_seo_content.py` proves a page cannot be created without sources, the full fact-check → A1 approval → publish lifecycle with audit rows, near-duplicate rejection, staff verification for visa pages, an owner-supplied daily publish cap, idempotent refresh tasks, inquiry/mock-derived ideas and a public endpoint that returns only published pages. `components/schema-org.test.tsx` proves JSON-LD output escapes script-breaking text.

## Inquiry form and Lighthouse (task 029b2)
`lib/attribution.test.ts` covers landing UTM/referral capture, origin-only referrers, dropped invalid/overlong values, one-capture-per-session storage and corrupt stored values. `components/inquiry-form.test.tsx` proves the form is disabled without an API base URL, validates a contact route and message, and posts the captured attribution with a bounded payload to `${API}/channels/web-form`. `e2e/inquiry.spec.ts` submits the real form with analytics denied, asserts the intercepted request body and asserts no request leaves the site's own host or the intercepted API host. The axe suite now includes `/inquiry`. `tools/lighthouse.mjs` starts the built site on its own port, runs Lighthouse's desktop preset over home, destinations, packages and inquiry, and fails below 0.9 for performance, accessibility or SEO; `npm run lighthouse` is a CI step.

## Security hardening and privacy workflows (task 038)
`tests/unit/test_rate_limit.py` proves sliding-window limits, separate auth/general buckets, keyed client digests, `Retry-After` and fail-closed store errors. `tests/unit/test_security_scan.py` proves secret/PII detection, synthetic allowlists, value-free findings and that `.env` paths are reported without being read. `tests/unit/test_red_team.py` and `tests/eval/test_security_red_team.py` prove every red-team case is contained and the eval runner records the `Red-team suite` gate. `tests/integration/test_health.py` proves strict CSP/`no-store`/security headers, conditional HSTS, `429` headers and middleware ordering, and auth/general bucket separation. `tests/integration/test_privacy.py` proves approval-gated export with an exact snapshot digest and PII-free audit, stale-digest `409` conflicts, owner-only erasure that anonymises PII, withdraws consents, writes an idempotent journal row and keeps financial/audit history, fail-closed retention with no defaults, scoped purging and audit, worker task and CLI behaviour, encrypted-column verification (including tampered-row findings without values), and the `/privacy` API role rules. `tests/integration/test_route_access.py` covers all four privacy routes and `tests/integration/test_schema.py` covers the `privacy_erasures` table and unique constraints.
