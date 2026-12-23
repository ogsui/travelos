# Live pilot: enablement checklist and startup guards (task 040)

This document describes the tooling and the human gates for leaving `MODE=shadow` and starting
`MODE=live` for a narrow two-week pilot. It does **not** enable live mode, create credentials or
change any autonomy level. Development and testing stay in `MODE=test` with synthetic data until
the owner explicitly signs the go-live checklist and supplies real configuration.

## How live startup fails closed
1. `Settings` (`src/travelos/core/config.py`) requires `MODE=live`, `LIVE_CONFIRMED=yes`, real
   infrastructure/LLM settings and an https `PUBLIC_BASE_URL`; the fake LLM provider is refused.
2. `create_app` calls `assert_live_ready(session_factory, settings)` in the lifespan before serving
   any request. It raises `PilotReadinessError` (process refuses to start) unless **every** gate in
   `src/travelos/pilot/checklist.py` passes against stored state:
   - all 13 go-live evidence references signed by the owner (`pilot_go_live_checklists`, append-only);
   - a `go` decision in `shadow_go_no_go` whose checklist was ready;
   - passed `rollback` and `backup_restore` drills in `ops_drills`;
   - every catalogue action has a stored `autonomy_policies` row at or below its catalogue default,
     no LOCKED action overridden, and no A1-default graduable action raised above A1;
   - exactly one channel at stage 1 `enabled` matching the approved pilot scope, with no active
     channel flag outside that staged plan;
   - evidence references and scope are owner-supplied pointers only — no legal wording, credentials
     or customer data is stored in the checklist, and audit rows contain only the canonical digest
     and item count.
3. `GET /ready` re-checks readiness in live mode and returns `503 {"error":"pilot_not_ready","missing":[...]}`
   if a gate later stops passing, or `503 pilot_readiness_unavailable` if the check cannot run.

## Evidence checklist (docs/08 go-live checklist + task 040 gates)
| Key | Owner evidence required |
|---|---|
| `accountant_tax_templates` | Accountant signed tax tables and invoice templates |
| `legal_dpdp_review` | Lawyer reviewed consent/DPDP/marketing setup |
| `backup_restore_tested` | Backups restore-tested + passed `backup_restore` drill |
| `kill_switches_rehearsed` | Kill switches rehearsed |
| `on_call_plan` | On-call plan and escalation path |
| `llm_no_training_agreement` | No-training LLM agreement in place |
| `locked_actions_verified` | All LOCKED actions verified in staging + no policy override |
| `staff_trained` | Staff trained (`docs/STAFF_TRAINING.md`) |
| `customer_disclosures_published` | Customer-facing disclosures published |
| `shadow_go_no_go_signed` | Owner signed `go` after the 30-day shadow run |
| `rollback_rehearsed` | Rollback rehearsed (`docs/PILOT_ROLLBACK_PLAN.md`) + passed `rollback` drill |
| `pilot_scope_approved` | Owner-approved single channel, product scope and staff roster references |
| `staged_channel_plan` | Staged channel plan recorded + stage 1 enabled |

## Staged channel enablement
`POST /pilot/checklist` and `POST /pilot/channels` are owner-only (`PILOT_WRITE` and an explicit
`actor_role == "owner"` check). Recording a stage never enables a kill switch or sends anything:
effective capability still requires the deployment operator switch **and** the owner's audited
`feature_flags` row. Stage 2 cannot be enabled until stage 1 is `enabled`; only one channel may be
`enabled` during the pilot; later stages can be `planned` or `rolled_back`. Replaying the same
transition is idempotent.

## First-two-weeks dashboard
`/pilot` (owner/admin/agent; `PILOT_READ`) shows readiness gates, the LOCKED action verification
table, staged channels, and 14-day deterministic counts from stored rows
(`GET /pilot/monitoring`): pending/decided approvals, open human tasks, open ops alerts,
outbound audit events, auto-approved LOCKED actions and effective channel flags.
`incident_free` is deliberately `null` with the note "Owner review required; no automatic incident
verdict" — no invented incident threshold or automatic scope expansion.

## Owner inputs still required
`TODO(owner)`: sign every checklist item, supply real references and configuration, run the
shadow-run go/no-go, rehearse rollback and restore, and review the first two weeks before widening
scope. All LOCKED actions in `docs/05_APPROVAL_MATRIX.md` remain catalogue-fixed; no autonomy level
is promoted by this task.
