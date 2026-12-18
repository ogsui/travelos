# Ops runbook (task 037 — mock only)

This runbook describes the **rehearsal** path. No hosting choice, backup bucket
or deploy credentials were supplied, so all backup/deploy operations are mock
adapters that record intent and never touch a host or file.

## Alert response
- `OpsService.evaluate_alerts(thresholds, metrics)` consumes owner-supplied thresholds for queue depth, error rate, approval latency, LLM cost and supplier failures. A fired alert is an idempotent `ops_alerts` row plus an audit entry; it does not change system state.
- On an open alert: check the metric snapshot in the row, confirm the source with the relevant dashboard (`/analytics` or `/controls`), and acknowledge only after a human identifies the cause. Never silence an alert by changing a threshold without owner approval.

## Restore drill
- `python -m travelos.observability.cli --mock restore-drill --snapshot-name synthetic-snapshot` creates, verifies and "restores" a deterministic mock snapshot, then records an `ops_drills` row with status `passed`.
- A real restore drill is **not** possible until the owner supplies a backup destination, retention policy and restore authorization. Record the real drill separately and attach its result here; do not mark the mock rehearsal as a production restore.

## Rollback rehearsal
- `python -m travelos.observability.cli --mock rollback --plan-key <key> --role owner` rehearses a rollback. Only `owner` or `admin` roles may call the mock; the drill row records the role.
- Production deploys and rollbacks need owner/admin approval. No real deploy path exists until hosting and credentials are supplied.

## Uptime and metrics
- The in-process `Metrics` registry is integer-only and deterministic. No external exporter or scraper is configured; a hosting decision is required before real uptime checks or dashboards can be wired.
