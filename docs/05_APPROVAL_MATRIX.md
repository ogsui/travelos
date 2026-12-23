# 05 Approval Matrix & Autonomy

## Levels
- **A0 Human does it.** System may prepare data only.
- **A1 AI drafts, human approves every instance.**
- **A2 AI acts, human reviews after the fact** (sample or all) with an undo/hold window where possible.
- **A3 AI acts autonomously**, monitored by metrics and alerts.

Levels live in `autonomy_policies` and are enforced by the ActionPolicy layer. Defaults below. Rows marked **LOCKED** cannot be raised by configuration.

## Defaults
| Action | Start | May graduate to | Notes |
|---|---|---|---|
| Capture lead, create inquiry, update CRM | A3 | — | Internal only |
| Bulk CRM import | A1 | — | **LOCKED**; an agent or owner must approve every batch before records are written |
| Customer merge | A1 | — | **LOCKED**; an agent or owner must approve each exact merge snapshot |
| Parse inquiry into requirement | A3 | — | Result shown to reviewers |
| Instant acknowledgement (approved template) | A1 in shadow, A3 live | — | Template text approved by owner |
| Clarifying questions to customer | A1 | A2 | After >= 95% approved-unchanged over 100 cases |
| Free-form sales reply | A1 | A2 for FAQ-type only | Price/availability promises are never free-form |
| Discount/negotiation within rules | A1 | — | Below floor: owner only |
| Supplier search, package build | A3 | — | Internal |
| Competitor price collection | A3 | — | Per-site flag; internal |
| Price calculation | A3 (deterministic) | — | Output reviewed via quote approval |
| Quote below profit floor / floor above ceiling | A0 (owner) | — | **LOCKED** |
| Send quote | A1 | A2 for simple products under value threshold | Owner decision after graduation criteria |
| Follow-up messages on open quotes | A1 | A2 | Approved cadence templates |
| Create payment link | A1 | A2 | |
| Record payment from signed webhook | A3 | — | Reconciled daily |
| Supplier payment / wallet funding | A0 | — | **LOCKED** |
| Fare revalidation | A3 | — | Blocks on tolerance breach |
| Booking / ticketing confirmation | A1 | — | **LOCKED** at A1 minimum |
| Cancel / amend / refund execution | A1 | — | **LOCKED**; AI computes charges, human executes |
| Invoice/receipt/voucher generation | A1 (accountant) | A2 after template sign-off | Gapless numbering enforced in code |
| Tax filing / return submission | A0 | — | **LOCKED**; AI prepares export only |
| Update master Excel / ledger | A2 | A3 | Daily reconciliation |
| Send travel documents | A2 | — | Automatic consistency check first; hold window |
| Visa guidance to customer | A1 | — | Only from authoritative source, cited |
| Disruption handling | A1 (urgent) | — | Pages staff immediately |
| Support FAQ answers (booking data/KB) | A1 | A2 | |
| Complaints, disputes, refund requests | A0/A1 | — | Human leads |
| Review/feedback request (consented) | A2 | A3 | |
| Publish a testimonial | A1 | — | **LOCKED**; consent_ref required |
| Birthday/anniversary/next-trip message (consented) | A1 | A2 | |
| Referral reward credit | A1 | — | |
| Campaign: audience definition | A1 | — | **LOCKED** for new audiences |
| Campaign: sends inside approved envelope | A3 | — | Caps, windows, suppression enforced in code |
| Cold outreach to non-consented contacts | Disabled | — | **LOCKED** OFF; owner enable per list with legal basis |
| Social post: evergreen, no price/offer | A1 | A2 | |
| Social post: price/offer/claim | A1 | — | Price accuracy check mandatory |
| Reply to comments/DMs | A1 | A2 for simple thanks/FAQ | |
| SEO article/page publish | A1 | — | Fact-check + sources required; visa/legal pages also need staff verification and a daily publish cap supplied by the owner |
| Public site content/deploy | A1 | — | Every page is a placeholder until owner approves copy, logo and domain |
| Ad campaign create/edit | A1 | — | Mock adapter only until owner supplies accounts; no real spend path |
| Ad budget increase | A0 (owner records it) | — | **LOCKED**; system only records owner id/time and cannot exceed the owner ceiling |
| Ad auto-pause on anomaly | A3 | — | Safety action only |
| Analytics reports/digests | A3 | — | |
| Apply an analytics recommendation | A1 | — | |
| Data export/deletion for a customer | A1 | — | **LOCKED** deletion needs owner |
| Change autonomy levels / business rules | A0 (owner) | — | **LOCKED** |
| Change a kill switch / feature flag | A0 (owner) | — | **LOCKED**; owner-only endpoint, audited before/after |

## Graduation rules
- Per action type, the tracker records proposals, approved-unchanged, edited, rejected, incidents (wrong outcome reached a customer or cost money).
- Suggest promotion only when: >= 100 instances, >= 95% approved-unchanged, 0 incidents in the window, owner explicitly approves the change.
- Auto-demote one level (and alert) if incidents > 0 in a 30-day window or approved-unchanged < 85% over the last 50.
- Promotions are per product class (e.g. domestic flights before international packages).

## Approval UX requirements
- Mobile-first; one-tap approve for simple items; side-by-side original message vs extracted requirement; fields the AI was unsure about highlighted; price breakdown with cost, margin, taxes; fare rules (refundable?) shown prominently; what changed since last revision; edit-in-place; mandatory reason on reject.
- Expiry and escalation: unanswered requests escalate (agent -> owner) after configurable timers; customers get a holding message from approved templates.
- Four-eyes (second approver) above the configured value threshold and for LOCKED financial actions.
- Every decision is audited with before/after.

## Implementation notes (task 005)
- The enforceable catalogue is `src/travelos/approval/matrix.py`. It encodes every row above, including `default_level`, `max_level`, `locked`, `owner_only`, four-eyes and notes. `docs/05_APPROVAL_MATRIX.md` remains the human source of truth; a change here must be mirrored there (and the catalogue test counts the LOCKED set).
- Resolution: A0 -> `deny`; A1 -> `needs_approval`; A2/A3 -> `auto` (A2 carries `review_after`). Stored levels are clamped to `max_level`; LOCKED actions always resolve to their fixed default. Unknown action types fail closed.
- Four-eyes is active when the catalogue flags it, the owner sets `requires_four_eyes`, or the instance value reaches the owner's `value_threshold_paise` (threshold `0` disables the value trigger). A four-eyes requirement downgrades an otherwise automatic decision to `needs_approval`, because two humans cannot be replaced by a machine.
- Owner-only changes go through `PUT /autonomy/policies/{action_type}` (`autonomy:write`, owner role only) and `AutonomyService.update_policy`. LOCKED actions and levels above the ceiling are rejected with `policy_locked` before any row is written, and every change is audited with before/after.
- Demotion is implemented as a daily worker hook. Promotion remains a human decision: the tracker records the data, the owner approves a promotion through the same endpoint, and there is no automatic raise. Task 035 wires the matrix's graduation criteria into a proposal tracker (`src/travelos/manager/rules.py`): both promote and demote outcomes become owner-facing proposals; the manager never changes a stored autonomy level itself.
- Approval requests carry a proposed-versus-final diff in the audit log (`approval.decided`); the table keeps both payloads. Escalation and expiry create owner `human_tasks` and emit events, so no unanswered request disappears.
- `docs/03_DATABASE.md` records the table columns; `docs/08_TESTING_EVAL.md` lists the tests that enforce these rules.
- The single LOCKED A0 row "quote below profit floor / floor above ceiling" is encoded as `quote.below_floor`. Because A0 is `deny`, task 015d does not open an `approval_requests` row for those prices: it creates an owner `human_tasks` row (`pricing.owner_decision`) that points at the stored calculation, and audits the request. The two statuses are distinguished in the task title, audit payload and `price_calculations.status`, not by a second action type; adding a separate matrix row needs the owner's agreement.
- Task 016a only turns an `ok` calculation into a quote revision. Task 016c2c1 adds the owner decision that lifts that block: the owner completes the `pricing.owner_decision` task and records an append-only `quote_price_overrides` row naming the reviewer, the reason, the source calculation and a deterministic replacement calculation at the total the owner chose. The revision then cites both the authorised calculation and the override. The matrix row is unchanged: it stays LOCKED A0, so the system never auto-approves and the override service refuses any actor that is not a signed-in, active owner. A `needs_config` calculation has no price to decide and cannot be overridden.
- Task 016c2c2 exposes that decision as `POST /quotes/price-overrides` with a new permission, `quotes:price_override`, which only the owner role holds (`_OWNER_PERMISSIONS`). The endpoint does not decide anything itself: it parses `calculation_id`, `owner_total_paise`, `reason` and an optional `decision_task_id`, calls `QuotePriceOverrideService.record` with the signed-in user and the tenant from the session, and returns the override id, the source and authorised calculations, the task, status, total, currency and decision time. An unknown or other-tenant calculation is `404 not_found`; every other refusal (wrong status, no open task, second decision, off-step total, blank reason) is `409` with the service's explanation. It never sends, quotes or moves money. The dashboard form remains task 017.
- Task 019a only uses the mock gateway. `payment.create_link` is submitted to the approval engine before a link is stored; an auto decision yields a fake URL, a needs-approval decision yields a pending link with no URL, and a denial creates nothing. The system never moves money. Reconciliation, reminders and refunds are 019b; a real gateway, approved template names and sandbox keys remain owner-supplied (`TODO(owner)` in `docs/04_INTEGRATIONS.md`).
- Task 019b adds the payment API behind `BILLING_READ`/`BILLING_WRITE` and a public HMAC-authenticated webhook route. Refund execution is recorded only after a human with billing permission calls the endpoint; the system never initiates a refund, and the DB constraint requires an executor and timestamp for `executed`. Reconciliation and reminder jobs create human tasks, never outbound messages — reminder templates are still owner-supplied (`TODO(owner)`).
- Task 020a enforces `booking.confirm` as a LOCKED human step in the orchestrator: a booking cannot reach TICKETING without a stored confirmation actor and timestamp, and the workflow guard `human_confirmed` is required for the first transition. Revalidation refuses to proceed when the owner tolerance is absent (`NEEDS_CONFIG`) and escalates a price move beyond it as an owner human task. The supplier port is the existing mock/simulator; real hold/ticketing rules from account managers remain owner-supplied.
- Task 020b exposes the booking API behind CRM permissions. `POST /bookings/{id}/confirm` records the signed-in person as confirmer; the A1 LOCKED rule is enforced in the service and workflow guard, not by a client flag. A supplier failure during ticketing is caught as a typed error, transitions the booking through `FAILED_PARTIAL -> NEEDS_HUMAN` and creates an owner human task; no automatic retry or payment happens. Ticket/voucher references and supplier payments are human-supplied records enforced by DB constraints (integer paise + currency, non-blank reference).
- Task 021a introduces the append-only ledger and gapless numbering foundation. `billing.invoice_generation` remains A1/A2 with accountant approval in 021b; this slice issues no invoice, applies no tax rate and files nothing (A0 export stays a human action). A missing accountant-approved series is NEEDS_CONFIG, and a ledger total that differs from the stored price calculation raises before any document exists.
- Task 021b issues invoices only after an authenticated accountant approves (`accountant_id` and `issued_at` are required by DB constraint). The API records the signed-in user; no client flag can approve. Issued/void invoices cannot be changed, and voiding creates a draft credit note for a fresh approval. No tax filing happens: A0 export remains a human action. Tax invoices fail closed with NEEDS_CONFIG when no approved tax table exists, and no real invoice format or legal wording is invented.
- Task 022b opens `documents.send` A2 approvals before any delivery. The delivery row stays `pending_approval`; the API does not mark it sent and does not call a channel. A checked bundle renders to fixture PDF bytes; the visa section says "To be confirmed" unless a verified, staff-approved source supplies wording, and weather/FX show "Not available" unless a caller supplies values. No visa rule comes from model memory.
- Task 023a grounds support answers only in approved KB articles with a source reference; anything else gets the fixed fallback. Change/cancel/refund requests open a human task with exact integer-paise charges from supplied rules (NEEDS_CONFIG when absent) and never execute the action. Complaints remain human-led, and support replies are not sent from this slice.
- Task 023b records disruptions as urgent owner tasks from trusted signal codes and complaints as high-priority owner tasks with typed codes only. `support.faq` opens an approval and an encrypted draft; no channel is called. Escalation contacts and the disruption playbook remain owner-supplied, so detection creates human tasks rather than paging a real number.
- Task 024a keeps testimonials and rewards behind the owner-approved matrix: publishing a testimonial is LOCKED A1 and needs a recorded approval plus a human publisher; referral rewards are A1 requests the system never pays. A testimonial requires a non-blank consent reference by service validation and DB constraint, so fabricated reviews cannot enter the system. No review request is sent and no review link is invented.
- Task 024b keeps `postsales.review_request` and `postsales.occasion_message` behind approval and checks consent, daily caps and send windows before creating a draft. No channel is called; the review link and occasion templates remain owner-supplied. A blocked message reports reason codes only, never customer contact values.
- Task 026a keeps new-audience approval LOCKED A1: a human must approve before any send is even conceptually allowed. Consent for channel/purpose and suppression checks happen when the audience is built, and excluded contacts are recorded with a reason rather than silently dropped. Templates are human-supplied text; no LLM generates customer-facing content here.
- Task 026b adds global STOP as a human control that overrides every campaign and auto-pause on quality spikes with owner-supplied thresholds. Cold outreach stays LOCKED OFF by a database constraint; the service method always refuses. Sends inside the approved envelope remain A3, but no channel call exists in this mock-only slice.
- Task 027a routes priced content through `social.post_priced` (A1) and evergreen content through `social.post_evergreen` (A1→A2). A price claim must cite an unexpired supplier snapshot; no model invents a price, offer or licence. No content is published from this slice.
- Task 027b adds brand-voice linting that fails closed without owner samples, slot filling that refuses unknown slots, and AI-image labels on generated asset scripts. Variants are human-written and each gets its own approval. No short-video file is rendered and no content is published.
- Task 028a keeps publishing mock-only: only an `approved` content draft can be scheduled, per-account kill switches default OFF and are re-checked at publish time, and an expired token blocks both scheduling and publishing. `publish_due` is idempotent per account/idempotency-key. Posts remain A1 human-approved; no platform call exists, so no real post can be made from this slice.
- Task 028b adds deterministic comment/DM triage and approval-gated replies. Only `thanks`/`faq` items may get a drafted reply, behind `social.reply` (A1→A2, "simple thanks/FAQ may graduate"); `complaint` and `other` items are human-led, and complaints raise a high-priority `human_tasks` row. Metric ingestion is read-only and audited; no reply is ever sent from this module.
- Task 040 keeps live enablement with the owner: `PILOT_WRITE` (`owner` only, plus a service re-check of `actor_role == "owner"`) gates `POST /pilot/checklist` and `POST /pilot/channels`; `PILOT_READ` is owner/admin/agent. Live startup refuses to serve unless every go-live evidence item is signed, the shadow run ended in a ready `go`, rollback and backup restore drills passed, every stored autonomy policy is at or below its catalogue default (no LOCKED override, no A1-default action raised above A1), and exactly one stage-1 channel matches the approved scope with no effective flag outside the staged plan. No autonomy policy is promoted by the pilot; widening scope after two weeks remains an owner decision through the existing owner-only policy endpoint. See `docs/PILOT_GO_LIVE.md`.
- Task 039 keeps the shadow-run go/no-go decision with the owner: `SHADOW_SIGNOFF` (`owner` only) plus a service re-check of `actor_role == "owner"` gate `POST /shadow/go-no-go`. `SHADOW_READ` is owner/admin/agent, `SHADOW_WRITE` is owner/agent, and accountant gets neither. A `go` decision is refused with `409 shadow_checklist_incomplete` until all five checklist gates pass (>= 30 days, >= 100 intakes, a weekly report with intake data, >= 1 feedback record, zero outbound audit events in the window); `no_go` is always allowed and `shadow_go_no_go` is append-only in ORM and database triggers. No autonomy level or approval policy is changed by signing: leaving shadow requires an explicit owner decision and the existing owner-only policy endpoint remains the only way to change a level.
- Task 038 adds `privacy.customer_export` (A1; owner/agent via `privacy:export`) and LOCKED owner-only `privacy.customer_delete` (A1; owner via `privacy:erase`). Both require an approved request whose snapshot digest and counts still match stored data; the self-approval rule applies, so an owner requesting erasure must have a different owner approve it. Applying erasure anonymises PII in place, withdraws consents and keeps invoices, ledger, bookings, approvals and audit rows. Export returns stored data only and audits counts/digest only; neither workflow sends anything or moves money.
