# Incident runbook — payment mismatch

Use when a gateway webhook, payment link status or reconciliation total does not match expectations.

1. **Do not move money**: TravelOS never captures, refunds or pays. No card data is stored; never ask a customer to send card details over chat/email.
2. **Gather references**: payment link id, gateway reference, event ids/statuses/occurred_at, invoice and ledger entries. Duplicate webhook events are ignored by `tenant_id,event_id`; late events never regress status.
3. **Reconcile**: compare gateway records (from the authorized gateway dashboard) with `payment_links`, `payment_events` and the accounting reconciliation export (integer-paise totals by currency). Do not edit or delete ledger entries or issued invoices; corrections use void + credit note through the approved flow.
4. **Customer remedy**: refunds are requested through `refund_requests` and executed by a human outside TravelOS, with the executing human recorded. Never mark a refund executed unless the money was actually returned.
5. **Verify signature/config**: if webhooks are failing, check the webhook secret is configured (missing secret fails closed) and the raw-body HMAC verification is intact. Rotate secrets only through the approved secret store.
6. **Record**: note the mismatch, resolution and any gateway ticket reference. Escalate suspected fraud to the owner and gateway immediately.
