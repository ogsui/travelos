# Security Policy

## Supported versions
TravelOS is pre-1.0 and developed on `main` with synthetic data in `MODE=test`. Security fixes are
applied to `main` and included in the next release tag. No backport window is committed yet;
`TODO(owner): confirm supported-version policy before any public release.`

## Reporting a vulnerability
**Do not open a public issue for a security problem.** Use GitHub's private vulnerability
reporting ("Report a vulnerability" on the repository's Security tab) or contact the repository
owner privately. Include:
- affected component/version and how to reproduce with **synthetic data only**;
- impact (e.g. PII exposure, approval bypass, credential leak, outbound send in shadow mode);
- any suggested mitigation.

Please do not include real customer data, real credentials or `.env` contents in a report.
The maintainer will acknowledge receipt, investigate, and coordinate a fix and disclosure with
you. `TODO(owner): confirm the target acknowledgement/disclosure timeline.`

## Built-in safety expectations
If you find a change that weakens any of these, treat it as a security issue:
- `MODE=test` and `MODE=shadow` never send to customers or suppliers; `MODE=live` refuses to start
  without `LIVE_CONFIRMED=yes`, required settings and a complete recorded go-live checklist.
- Every outbound channel, scraper, ad and social capability has an operator kill switch and an
  audited owner flag, both defaulting OFF.
- Money is integer paise + currency in deterministic code; the system never moves money.
- LOCKED actions in `docs/05_APPROVAL_MATRIX.md` always require a human.
- Encrypted PII is redacted in logs and prompts; secrets/PII are checked by
  `python -m travelos.security.scan` (which never reads `.env`).

See `docs/07_SECURITY_COMPLIANCE.md`, `docs/THREAT_MODEL.md` and `docs/runbooks/` for controls
and incident procedures.
