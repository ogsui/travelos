# Incident runbook — data leak

Use when customer PII, credentials, internal prices or documents may have been exposed outside authorized staff.

1. **Contain access**: owner disables the affected integration/channel kill switch, revokes portal links and sessions if credentials or links leaked, and rotates any exposed secret through the approved secret store (never paste secrets into tickets or chat).
2. **Scope the data**: identify what was exposed, to whom and when — use audit rows, `approval_requests`, portal link records and document delivery rows. Do not copy PII into the incident log; reference ids only.
3. **Stop ongoing exposure**: check `.env` is not tracked, run `make security-scan` and `make encryption-check`; remove any committed secret and rotate it (history rewrite is an owner decision).
4. **Customer action**: if PII was exposed, the owner (with counsel) decides on notification and whether a data-principal request (export/erasure) applies. Export and erasure run only through the approval-gated `/privacy` workflow; erasure is owner-only, cannot be self-approved and keeps financial/audit records.
5. **Reporting**: DPDP/CERT-In reporting obligations and timelines must be confirmed with counsel; the system does not assume legal deadlines.
6. **Post-incident**: document root cause, update the threat model/runbook and add a regression test (e.g. red-team case or scanner rule) before closing.
