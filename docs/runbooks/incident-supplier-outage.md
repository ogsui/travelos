# Incident runbook — supplier outage

Use when a supplier portal/API, mock adapter dependency or inventory source is unavailable or returns errors.

1. **Confirm scope**: check health/readiness and the supplier adapter status. The circuit breaker and retry/backoff in the adapter should open after repeated failures; do not hammer the provider or bypass throttling.
2. **Mark unavailable**: if a portal run hits CAPTCHA, OTP/MFA or an access-denied/anti-bot block, pause automation, notify an authorized operator to complete the challenge interactively in the authorized session, and record the run as `unavailable` if access is not restored. Never solve challenges programmatically, rotate proxies/fingerprints or continue after a block.
3. **Switch to manual**: staff may enter supplier quotes manually or use another licensed/authorized source. Do not invent availability, prices or confirmation.
4. **Customer impact**: if quotes or bookings are delayed, staff contact affected customers with owner-approved wording. No automatic message is sent.
5. **Recovery**: resume only after explicit operator confirmation that access is restored, then verify the circuit breaker closes and queued work drains without duplicate calls (idempotency keys).
6. **Record**: note the provider, outage window, fallback used and affected inquiries/bookings; open a backlog item if the adapter needs better handling.
