# Pilot rollback plan (task 040)

A rollback returns the agency to manual operation without losing audit, financial or CRM history.
It is a **human procedure**: no code in TravelOS disables a kill switch, reverts a deployment or
deletes records when a rollback is requested. The readiness gate only checks that a rollback
rehearsal (`ops_drills.kind = 'rollback', status = 'passed'`) and a backup restore drill
(`ops_drills.kind = 'backup_restore', status = 'passed'`) were recorded.

## Trigger (owner decision)
Roll back immediately if any customer receives a wrong price, an unapproved message or a wrong
document; if a LOCKED action is bypassed; if consent/suppression is violated; if supplier or
payment state cannot be reconciled; or if the owner decides the two-week pilot is not safe.

## Steps (authorized operator + owner)
1. **Stop outbound traffic**: turn OFF the enabled channel kill switch at the deployment level
   (`KILL_SWITCHES__<CHANNEL>=false`) and record the owner's OFF decision in `feature_flags`.
   The operator switch cannot be undone from the dashboard. Check `/pilot` and `/controls` that
   no channel flag remains effective.
2. **Pause inbound automation and background jobs**: stop the worker/beat processes using the
   hosting provider's approved procedure; leave the API up in read-only inspect mode if needed.
3. **Freeze approvals**: tell staff not to decide pending requests in TravelOS; handle any in-flight
   quote, booking or payment manually using the agency's existing process. Record the manual
   outcome against the relevant human task.
4. **Record the rollback stage** in `/pilot` (`POST /pilot/channels` with status `rolled_back`) and
   record an `ops_drills` rollback rehearsal/execution with a real external reference.
5. **Reconcile**: compare recorded customer payments, issued invoices, booking references and
   outbound audit events against the manual log. Follow `docs/runbooks/` for the specific incident
   (wrong message, wrong price, double booking, data leak, payment mismatch).
6. **Restore only from a verified backup** if data was corrupted; follow `docs/runbooks/ops.md`
   and never restore over live data without the owner's sign-off.
7. **Post-review**: owner reviews incident cause, updates the checklist evidence and repeats the
   rehearsal before attempting another live start. `MODE=live` will refuse to start while any
   readiness gate is missing.

## Rehearsal before go-live
The mock rehearsal (`OpsService.rollback_rehearsal`, task 037) records a deterministic drill row;
it is **not** a production restore. Before signing `rollback_rehearsed`, the owner must rehearse
the real hosting rollback with the actual operator switch, worker stop and restore check, and
store only the reference/ticket ID in the checklist.

`TODO(owner)`: supply hosting, operator access, backup destination and the real rehearsal reference.
