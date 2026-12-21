# Incident runbook — double booking

Use when two customers are confirmed for the same supplier inventory or the same booking was confirmed twice.

1. **Stop confirmations**: owner turns OFF the booking/ticketing channel kill switch and pauses any automation that could confirm another booking.
2. **Gather facts**: locate both booking rows, their quotes, supplier offer references, confirmation actors/times and any idempotency keys. Check `booking_attempts` for a duplicate supplier call or a retried request with a different key.
3. **Human supplier contact**: an authorized staff member contacts the supplier to confirm actual availability and options. TravelOS never invents supplier availability, alternative inventory or prices.
4. **Customer remedy**: owner decides on rebooking, alternative or refund/cancellation. Refunds and cancellations are LOCKED human actions recorded in the approval flow; the system does not move money.
5. **Prevent recurrence**: verify idempotency keys are reused on retries and that confirmations remain behind `booking.confirm` approval. Add a test for the failing path before closing.
6. **Record**: write an incident note with booking ids, timeline and decisions; keep all audit rows intact.
