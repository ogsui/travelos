# TravelOS — build pack for OpenCode

[![CI](https://github.com/ogsui/travelos/actions/workflows/ci.yml/badge.svg)](https://github.com/ogsui/travelos/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)

An AI-assisted operating system for a travel agency: lead capture, WhatsApp/email conversations, supplier + competitor price comparison, deterministic pricing, quotes, approvals, payments, booking, GST billing, travel documents, support, post-trip loyalty, outreach, social/SEO/ads, analytics. Built for real use; developed and tested on synthetic data; rolled out through shadow mode then a narrow pilot.

The system is built one task at a time from `AGENTS.md`, `docs/` and `tasks/`. All development and testing use **synthetic data with `MODE=test`**; no production data, real message sends or money movement are enabled.

## Current status
- **Tasks 001–040 delivered** — foundation, safety gates, workflow/approval engines, LLM gateway, CRM, channels, inquiry parsing, pricing, quotes, payments, booking, billing, documents, support, post-sales, outreach, marketing content, social publishing, the public site, SEO content, ads, cross-channel lead capture, analytics dashboards, traced weekly digests, manager sweeps, mock accounting exports, mock ops rehearsals, security/privacy hardening (rate limiting, strict security headers, secret/PII and encryption checks, red-team suite, approval-gated DPDP export/erasure, fail-closed retention and incident runbooks), the 30-day shadow run and live pilot readiness/monitoring. Real workbook/format checks, real restore/rollback rehearsals, go-live evidence and live enablement remain owner-gated.
- Everything provider-dependent (WhatsApp/Meta, Google Business Profile, Search Console, payment gateway, supplier APIs, ad platforms) is a mock or a fail-closed port until the owner supplies official docs, authorized accounts and credentials. Nothing is published automatically: site/SEO/ad publishes stay behind A1 human approval. Retention periods are unset by default and the retention job fails closed with `NEEDS_CONFIG` until the owner supplies them.
- CI runs Python lint/typecheck/tests + eval, dashboard checks, public-site checks (including Lighthouse) and the secret/PII scanner plus `pip check` on every push to `main`. See `git log` for per-task history and `tasks/INDEX.md` for the plan.

## Quickstart (Docker)
Needs Docker Desktop with the WSL 2 backend. `docker compose` is sufficient; `make` is optional.
```sh
cp .env.example .env
# Required even in test mode: customer PII is encrypted at rest. Generate once
# and keep it — changing the key makes existing ciphertext unreadable.
python -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
# paste the result into .env as ENCRYPTION_KEY=...

make up        # or: docker compose up -d --build
# Seed inside the container so no host Python/venv is needed:
docker compose run --rm api python -m travelos.admin.seed
# There is no sign-up screen yet; create one login and note the password it prints:
docker compose run --rm api python -m travelos.admin.create_user \
  --email owner@travelos.test --role owner
curl http://localhost:8000/health
curl http://localhost:8000/ready
# dashboard http://localhost:3000 · mailpit http://localhost:8025 · API docs http://localhost:8000/docs
```
`docker compose up` runs a one-shot `migrate` service (`alembic upgrade head`) before the API starts, so a fresh Postgres volume is upgraded automatically. Seeding is still a separate step; without it the database has no policies or synthetic CRM rows. `make seed` does the same from a host venv.

Owner and admin logins must have TOTP before they can sign in. After the password step returns `403 mfa_enrollment_required`, call `POST /auth/mfa/enroll` with the same credentials, add the returned `otpauth_uri` to an authenticator app, then log in with the current code. `--role agent` does not require MFA, which is convenient for a first look.

Caveats: `/ready` only reports that configuration loads (it does not probe Postgres or Redis yet), and `create_user` refuses any mode except `test`. Both are tracked in `docs/BACKLOG.md`.

MinIO is not part of the default stack: it deleted its Docker Hub images and now needs an authenticated `quay.io` pull, and no code uses object storage yet. Enable it later with `docker compose --profile storage up`.

On a low-memory machine, build the two images one at a time (`docker compose build api` then `docker compose build web`); building everything in parallel can exhaust a 6 GB host.

Reset everything including the volumes with `docker compose down -v`, then `docker compose up -d --build` and re-seed.

`make check` runs lint + `mypy --strict` + the full pytest suite. `make eval` runs the eval gates; `make eval-inquiry` runs the parser eval. Web checks are separate: `make web-check`, `make web-e2e`, `make web-e2e-flows`, `make site-check`, `make site-e2e`, `make site-lighthouse`. `make seo-refresh` creates human review tasks for SEO pages due for refresh. Security/privacy checks: `make security-scan` (tracked-file secret/PII scan, never reads `.env`), `make encryption-check ARGS="--database-url ..."`, `make red-team` and `make privacy-retention` (fails closed with `NEEDS_CONFIG` until the owner sets `RETENTION_*` days). `make logs` follows the stack; `make down` stops it.

Local ports: API `8000`, dashboard `3000` (Playwright `3100`), public site `3200` (Playwright `3201`, Lighthouse `3202`).

## Quickstart (no Docker, Windows or Linux)
Python 3.12 is enough for the checks; Node 22+ is only needed for the dashboard.
```sh
python -m venv .venv
# Windows:
.venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\python -m pytest
.venv\Scripts\python -m travelos.inquiry.eval --mode fake
.venv\Scripts\ruff check .
.venv\Scripts\mypy src
# Linux/macOS: source .venv/bin/activate, then pip install -e ".[dev]" and make check
```
On Windows without GNU Make, run the underlying commands directly (`python -m pytest`, `ruff`, `mypy`) or install Make. `make up` still requires Docker Desktop.

## Open source & community
Licensed under [MIT](LICENSE). Contributions are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md),
follow the [Code of Conduct](CODE_OF_CONDUCT.md), and see [CHANGELOG.md](CHANGELOG.md) for release
history. Report security vulnerabilities privately as described in [SECURITY.md](SECURITY.md) —
never in a public issue. Dependabot proposes weekly dependency updates; all changes still require
review and green CI.

## Working on the next task
1. Open a terminal in this folder and run `opencode`. `AGENTS.md` and `opencode.json` load automatically.
2. Choose a model with `/models`; strong models help for state machines, pricing, billing and migrations.
3. **Free-tier models may train on your prompts. Only synthetic data, never real customer data, keys or `.env` contents.**
4. Run `/task NNN`, read the task's "Read first" docs, write tests first, implement, then `make check` (plus web/eval checks where relevant).
5. Read the task report, review the diff, commit as `task-NNN: summary`, push `main` and wait for CI. Start a new session for the next task; `/review` and `/status` remain available.

## Demo path
The task 018 replay tool takes a synthetic inquiry through parsing, supplier simulation, packaging, pricing, a branded PDF quote and the approval screen. The public site (`web/site`), staff dashboard (`web/dashboard`) and owner-gated SEO/ad pipelines are demonstrable with fixtures; real TBO/Riya, Meta, Google Ads and Search Console integrations come only after the owner supplies access and official docs.

## Do these now (non-code, they block later tasks)
- [ ] Interview the owner and accountant with `docs/11_BUSINESS_RULES_INTERVIEW.md`; fill `config/business_rules.yaml` (copy from the example).
- [ ] Time one real quote end to end and collect 20 anonymised past quotes + 10 invoices + the master Excel/tax workbook layout.
- [ ] Ask TBO/Riya the questions in `docs/04_INTEGRATIONS.md`; request sandbox access.
- [ ] Start Meta Business verification + WhatsApp Business number; list social accounts and who owns the logins.
- [ ] Pick a payment gateway; start the account.
- [ ] Find out where the existing customer list lives and what consent evidence exists.
- [ ] Choose an LLM provider for real data with a no-training agreement (before shadow mode).
- [ ] Supply the public-site domain, logo, approved copy and a production `API_BASE_URL`; approve every A1 publish.
- [ ] Supply Search Console access, Meta app review/GBP access and Google Ads/Meta Ads developer tokens plus absolute billing caps.
- [ ] Confirm absolute spend caps, anomaly thresholds, referral/reward policy and SEO publish cadence; none are defaulted in code.
- [ ] Confirm retention periods per category (`RETENTION_MESSAGE_DAYS`, `RETENTION_TRAVELLER_DAYS`, `RETENTION_ANALYTICS_DAYS`), the erasure/anonymisation policy and counsel/CA review items in `docs/07_SECURITY_COMPLIANCE.md`; the retention job stays fail-closed until supplied.
- [ ] Run the 30-day shadow run in `MODE=shadow`: staff copy in real inquiries and record what they did, review weekly reports at `/shadow`, and the owner signs the go/no-go checklist before live mode.
- [ ] Sign the live go-live checklist (`docs/PILOT_GO_LIVE.md`), rehearse rollback (`docs/PILOT_ROLLBACK_PLAN.md`), complete staff training (`docs/STAFF_TRAINING.md`) and review the first two weeks at `/pilot` before widening scope.

## Where I used human approval
See `docs/05_APPROVAL_MATRIX.md`. Always human: moving money, booking/ticketing confirmation, cancellations/refunds, below-floor prices, new campaign audiences, ad budget increases, testimonials, tax filing, data deletion. Most everything else starts as "AI drafts, human approves" and earns autonomy from measured results.

## Layout
```
AGENTS.md  opencode.json  README.md  Makefile
.opencode/commands/   /task /review /status
docs/    00 vision · 01 requirements · 02 architecture · 03 database · 04 integrations
         05 approval matrix · 06 pricing · 07 security/compliance · 08 testing/rollout
         09 coding standards · 10 roadmap · 11 business-rules interview · DECISIONS · BACKLOG
         THREAT_MODEL · runbooks/ (ops rehearsal + incident procedures)
tasks/   INDEX + 40 task files
src/travelos/<module>/   domain + services + adapters + api; integrations are mocks until owner access
web/dashboard/   staff app (approvals, inbox, controls, ads, analytics, shadow run, pilot)
web/site/        public site (placeholder copy, inquiry form, consent, SEO content)
data/            synthetic fixtures and eval gold sets only
migrations/      Alembic revisions (currently through 0050)
config/          business_rules.example.yaml
prompts/         versioned prompt files with schemas
```
