Runbooks live here:
- `ops.md` — task 037 mock alert/restore/rollback rehearsals and the owner gate for real deploys.
- `incident-wrong-message.md` — a wrong message reached a customer/supplier.
- `incident-wrong-price.md` — a wrong price, tax or offer was quoted or published.
- `incident-double-booking.md` — duplicate or conflicting booking confirmation.
- `incident-data-leak.md` — suspected PII/credential exposure and DPDP follow-up.
- `incident-supplier-outage.md` — supplier/portal outage, CAPTCHA/OTP pause and fallback.
- `incident-whatsapp-restricted.md` — WhatsApp number flagged or quality drop.
- `incident-payment-mismatch.md` — gateway/webhook/reconciliation mismatch (no money moves from TravelOS).
- `restore-from-real-backup.md` — procedure and owner gates for a real restore (not yet rehearsed against production).

Until a real procedure has been rehearsed with the owner, use `docs/07_SECURITY_COMPLIANCE.md`, `docs/THREAT_MODEL.md` and the approval matrix to decide who must act; never improvise a real-customer remedy in `MODE=test`.
