# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]
### Fixed
- UUIDv7 IDs are now strictly monotonic within the same millisecond (RFC 9562 `rand_a` counter), eliminating rare reverse-ordering of audit rows written in one transaction. Fix counter-overflow handling so an overflowed millisecond stays ahead of subsequent same-millisecond calls instead of being reseeded backwards; explicit backfill timestamps still encode exactly their requested millisecond.
- Log and prompt redaction now preserve UUIDs instead of matching digit runs inside them as phone/Aadhaar/card identifiers, eliminating a flaky audit assertion; real phone numbers are still redacted.
- Dashboard: upgraded `vitest` to `5.1.2` to satisfy `@testing-library/jest-dom@8`'s optional peer range and make `npm ci` resolve under npm 10 in CI.
- Public site lockfile refreshed to patched `ws` 8.23.4 (and transitive minimatch/brace-expansion fixes), clearing the high-severity `npm audit` failure in CI.
- Inquiry parser value guard now rejects `"3 lakh each"` totals, child ages used as adult counts, negated destinations and swapped origin/destination roles; it accepts negated per-person phrases (`"3 lakh total, per person nahi"`), `80k` budgets and the Bombay→Mumbai alias. Remaining blind spots are recorded in `docs/BACKLOG.md`; human review still stays.

### Added
- 240-case template-generated **smoke set** (`travelos smoke-set`, corrected lakh multiplier: 3 lakh == 30,000,000 paise) plus 60 **hand-written varied holdout** cases (`travelos holdout-set`) with manifests and gold validation; README restructured with a Mermaid flow, honest results table, two design decisions and an explicit agent-role statement.
- Holdout label rules bumped to version 2 to match `prompts/inquiry_parser.md`: ranges and caps use the stated upper bound (e.g. `2-2.5 lakh tak` → 25,000,000 paise), per-person budgets stay null and ambiguous; 11 holdout labels updated, stray Chinese characters removed from `holdout_044`, files regenerated and refrozen with SHA-256 hashes, and an independent-authoring brief added (`docs/HOLDOUT_AUTHORING_BRIEF.md`). `human_validated` remains false.
- Provider-mode accuracy, cost, latency and failure publication remain pending owner-approved no-training models and privacy sign-off.
- Read-only `/operations` dashboard and `GET /bookings` (CRM_READ) showing stored bookings and invoices with per-role `403` degradation and no write controls.
- Live-mode readiness probes (PostgreSQL `SELECT 1`, Redis `PING`) and a Prometheus text `/metrics` endpoint backed by unlabelled integer HTTP counters/durations.
- CI database verifier (`travelos db-check`): migration upgrade/downgrade/upgrade roundtrip and encryption-at-rest check on embedded PostgreSQL or a configured database.
- CycloneDX 1.5 SBOM generator (`travelos sbom`) from stdlib package metadata and npm lockfiles, licence inventory with NOASSERTION/copyleft review flags, SBOM CI artifact and release checksums.
- Measured synthetic Reliability and Speed eval gates via `travelos reliability-check` (11 injected faults) and `--replay-report` / `--reliability-report` options on `travelos eval.runner`, plus CI enforcement.
- Installable Python package: `travelos` CLI entry point, public typed API (`create_app`, `Settings`, `Mode`, `TravelOSClient`, `resource_path`), generated `docs/API_REFERENCE.md` from OpenAPI with `api-reference`/`routes`/`status` CLI commands, PEP 561 `py.typed`, wheel/sdist asset packaging (prompts, config, synthetic/eval fixtures, migrations), resource overrides, CI wheel build + clean-venv smoke test, and `docs/PACKAGING.md`.
- Open-source hygiene: MIT metadata aligned across `LICENSE`, `pyproject.toml` and both web apps;
  `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, GitHub issue/PR templates, Dependabot
  configuration and automated hygiene checks (`tests/unit/test_oss_hygiene.py`).

Version naming: `0.0.1` carries the codename **Blueprint** (exposed as `__version_name__` and in `/health`). An earlier `v0.1.0` GitHub Release remains published; code versioning restarts at `0.0.1` per owner request and the next tag should be `v0.0.1`.

## [0.0.1] - 2026-12-26 — Blueprint
### Added
- Tasks 001–040: foundation (settings/modes, audit, workflows, approvals, LLM gateway, synthetic
  fixtures), CRM and consent, channels, inquiry parsing, supplier/competitor snapshots, deterministic
  pricing, quotes/PDFs, payment recording, booking orchestration, billing/ledger, documents,
  support, post-sales, outreach, marketing content, social publishing, public site, SEO, ads,
  cross-channel lead capture, analytics, digests, manager sweeps, accounting exports, observability
  and ops rehearsals, security/privacy hardening, 30-day shadow run tooling, and live pilot
  readiness/monitoring guards.
- Dashboard (`web/dashboard`) and public site (`web/site`) with accessibility and browser suites;
  CI covering Python, both web apps, eval gates and secret/PII scanning.
### Security
- Upgraded dashboard Next.js 16.4.3 → 16.5.3 and resolved transitive npm advisories
  (`npm audit`: 0 vulnerabilities); enabled `experimental.agentUpgrade: "security"`.
- Added rate limiting, strict security headers, secret/PII scanning, encryption verification,
  red-team suite, approval-gated DPDP export/erasure and fail-closed retention (task 038).
### Notes
- All provider integrations remain mocks or fail-closed ports until the owner supplies official
  docs, authorized accounts and credentials. Development and tests use synthetic data in
  `MODE=test`; real customer data and real sending/money movement require explicit owner sign-off.

[Unreleased]: https://github.com/ogsui/travelos/compare/v0.0.1...HEAD
[0.0.1]: https://github.com/ogsui/travelos/releases/tag/v0.1.0
