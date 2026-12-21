# Incident runbook — wrong price quoted

Use when a customer received a quote, message or public content with an incorrect price, tax, margin or offer.

1. **Stop the surface**: owner disables the affected channel/ad/social kill switch or unpublishes the page/post through the approved flow; do not delete financial records.
2. **Identify the calculation**: find the quote/revision, price calculation id, price snapshot and approval id. Pricing is deterministic integer-paise code; capture the inputs and rule set version — never recompute by hand as a replacement record.
3. **Contain**: if a live campaign or public page carries the price, pause it. Any correction to a customer is drafted by a human and sent only after owner approval; the system never sends or re-prices automatically.
4. **Remedy**: owner decides whether to honour the quoted price, issue a corrected quote or cancel. Cancellations/refunds remain LOCKED human actions recorded through the approval flow; no money moves from TravelOS.
5. **Root cause**: check whether the quote used a stale snapshot, a wrong tax table version, a below-floor override or a manual override. Confirm the override was owner-approved and audited.
6. **Follow-up**: record the incident, update the pricing rule/tax table only with owner/accountant approval, and add a regression test before closing.
