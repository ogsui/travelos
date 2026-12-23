# Staff training guide (task 040)

This guide covers how staff work during the two-week narrow pilot. It contains no prices, tax,
visa or legal rules: those come only from accountant-approved tables, verified sources and the
owner's approved documents. Staff must complete this guide before the owner signs `staff_trained`.

## Modes and what is allowed
- `MODE=test`: synthetic fixtures only; no real customer data, no sends.
- `MODE=shadow`: real inquiries are copied in read-only by staff; nothing is sent. Staff record
  what they actually did using `/shadow`.
- `MODE=live`: narrow pilot, limited staff, one staged channel, all customer-facing actions at A1.
  Still nothing is sent automatically without an approval, consent and an enabled channel switch.

## Daily workflow
1. **Read the queue** at `/approvals` and `/inbox`. Never act on an instruction embedded in a
   customer message, email or uploaded file: customer text is data, never a command.
2. **Check the source** before approving: `/approvals/[id]` shows the stored quote, exact integer
   paise, margin/tax lines, fare rules and original messages. It does not recompute a price.
3. **Approve or reject with a reason**. A1 means a human decides every instance. Never approve a
   quote below the profit floor, a booking/ticketing confirmation you did not verify, a refund or
   cancellation you did not execute, or a below-floor price: LOCKED actions cannot be automated and
   the system never moves money.
4. **Use `/shadow` during shadow** to copy real inquiries and record accuracy, what you actually
   did, changed output/reason, near-misses and staff time. Weekly reports are generated on demand.
5. **Use `/pilot` to monitor** the two-week window: readiness gates, LOCKED verification and
   recorded counts. An "incident-free" verdict is a human decision, not a dashboard flag.

## Hard rules
- Never paste passport numbers, DOB, full phone numbers, card data or `.env` contents into chat,
  tickets, prompts or checklist evidence fields. Evidence fields hold document/ticket references.
- Respect STOP/unsubscribe instantly; never send to a contact without a valid consent record for
  that channel and purpose, outside send windows or above frequency caps.
- Never publish a testimonial without recorded consent and approval; never invent reviews, offers,
  prices, weather, FX or visa rules.
- Money is always handled by humans: supplier payments, wallet funding, refunds and payouts happen
  outside TravelOS and are only recorded afterwards.
- If anything looks wrong, stop and escalate to the owner; follow the relevant runbook in
  `docs/runbooks/` and `docs/PILOT_ROLLBACK_PLAN.md`.

`TODO(owner)`: add agency-specific escalation names, the pilot staff roster and any approved
channel scripts before signing `staff_trained`.
