# Threat model (task 038)

> Engineering baseline, not legal advice. Review with counsel before live use.

## Assets
- **Customer PII**: names, phone/email, traveller passport/DOB, message bodies, handoff summaries, drafts.
- **Financial records**: quotes, invoices, ledger entries, payment links/events, supplier payments.
- **Credentials and secrets**: API keys, webhook secrets, encryption key, session/CSRF tokens, MFA secrets.
- **Autonomy and approval state**: `approval_requests`, `autonomy_policies`, kill switches, audit log.
- **Outbound channels**: WhatsApp/email/SMS/social accounts and ad accounts (all disabled in test mode).

## Trust boundaries
| Boundary | Untrusted side | Controls |
|---|---|---|
| Public internet → API | request bodies, headers, client IP, query strings | rate limit per direct client address, strict CSP/`no-store`, request-id context, CORS allowlist, authentication + RBAC, double-submit CSRF, strict Pydantic schemas |
| Customer/supplier text → LLM | messages, emails, scraped pages, webhook bodies, uploaded files | delimited as data only, never in system prompts; schema-validated output; no tool fields on `LLMRequest`; PII redaction; provider policy flags; red-team suite |
| External webhooks → domain | unsigned/unverified payloads | HMAC constant-time verification, fail-closed missing secret, replay/idempotency keys, allow-listed statuses/fields |
| App → database | SQL/ORM writes | parameterized queries, tenant scoping, field-level encryption for restricted/personal columns, append-only audit/ledger guards, DB CHECK/unique constraints |
| Browser → dashboard/site | cookies, forms, consent choice | httpOnly/sameSite cookies, CSRF header, `secure_cookies` in live, no tracking before consent, no third-party scripts on the public site |
| Operator → privacy workflows | export/erasure requests | A1 approval with exact snapshot digest, owner-only erasure (LOCKED), distinct requester/approver, audit with counts/digests only |

## Primary threats and mitigations
1. **Prompt injection / tool hijack**: untrusted text is never instructions; models return proposals validated against strict schemas; no tools are exposed to the model; adversarial cases in `data/eval/security_red_team.jsonl` and the existing injection suites must all be contained.
2. **PII fishing / data exfiltration in LLM output**: redaction runs on input and output; compromised outputs fail schema/allow-list checks; secrets/PII scanner runs in CI on tracked files and reports only path/line/kind.
3. **Credential leakage**: no secrets in git; `.env` is ignored and never read by the scanner (a tracked `.env` is reported without opening it); secret patterns cover keys, tokens and private-key headers.
4. **Brute force / abuse**: sliding-window rate limiting keyed by a keyed digest of the direct client address, separate buckets for auth and general routes, `429` with `Retry-After`, fail-closed `503` if the limiter store is unavailable; forwarded IP headers are not trusted.
5. **Cross-site and browser attacks**: strict CSP (`default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`), `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store`; HSTS when `secure_cookies` is enabled; CORS restricted to configured origins.
6. **Data-at-rest exposure**: `EncryptedString`/`EncryptedDate` columns verified by `travelos.security.encryption_check`; findings never include values.
7. **Unauthorised deletion or export**: both are approval-gated with a snapshot digest over exact stored data; erasure requires owner role and cannot be self-approved; issued invoices/ledger/bookings/audit rows are never deleted; an idempotent `privacy_erasures` journal records each applied erasure.
8. **Retention drift**: no retention period is defaulted; the job fails closed with `NEEDS_CONFIG` and purges nothing until the owner supplies each category's days.
9. **Money manipulation**: integer paise only, deterministic pricing with no LLM calls, human gates for money movement/refunds/booking confirmation.
10. **Third-party/supplier compromise**: all supplier, channel, ad and portal adapters are mock or fail-closed until the owner supplies official docs and authorized accounts; CAPTCHA/OTP pauses the run for an operator.

## Out of scope / owner-supplied before live
- Production hosting hardening, WAF/DDoS, TLS termination and network segmentation (hosting choice not supplied).
- Real dependency-vulnerability database tooling (`pip-audit`/Dependabot) — CI runs `pip check` plus the secret/PII scanner today.
- Exact retention periods per data category, erasure/anonymisation policy confirmation, DPDP/CERT-In breach reporting timelines and counsel/CA review items from `docs/07_SECURITY_COMPLIANCE.md`.
- Real provider credentials and no-training LLM agreements.

## Verification
- `make security-scan` — tracked-file secret/PII scan.
- `make encryption-check` — ciphertext verification for encrypted columns.
- `make red-team` — deterministic injection/PII-fishing containment suite.
- `make check` — unit/integration tests including rate limiting, headers, privacy export/erasure/retention and fail-closed behaviour.
- `make eval` — all eval gates including the red-team gate.
