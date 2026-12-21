# Runbook — restore from a real backup

> **Not yet rehearsed against production.** No backup destination, hosting choice or restore credentials have been supplied. `docs/runbooks/ops.md` covers the mock rehearsal only; never present that mock as a production restore.

1. **Declare the incident**: owner decides a restore is needed (data corruption, accidental deletion, failed migration). Freeze writes/deploys and disable outbound kill switches.
2. **Identify the target**: record the affected database/service, desired recovery point (RPO) and recovery time objective (RTO), and the last known-good backup timestamp. Owner supplies the backup location and retention policy.
3. **Restore into isolation**: an authorized operator restores the backup to a separate instance/database first, using the approved hosting tools. Verify migration revision matches the expected Alembic head (`alembic current`) and run `make encryption-check` against the restored database using the correct key.
4. **Validate**: run smoke checks (`/health`, `/ready`, login, a synthetic or read-only record check) and compare key row counts/ledger totals with expectations. Do not test against real customers by sending messages.
5. **Cut over**: only with owner approval, point the application at the restored store, re-enable services and kill switches deliberately, and monitor for duplicate outbox/side-effect processing (idempotency keys should prevent duplicate sends/charges).
6. **Record**: write an `ops_drills`/incident note with backup id, restore time, validation results and approver. Note any data lost between the backup and incident time and follow the data-leak/wrong-message runbooks if customer impact occurred.
7. **Follow-up**: update the backup/restore procedure and schedule a real restore rehearsal with the owner before go-live.
