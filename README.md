# TravelOS

[![CI](https://github.com/ogsui/travelos/actions/workflows/ci.yml/badge.svg)](https://github.com/ogsui/travelos/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)

TravelOS is an AI-assisted operating system for a travel agency that runs family holidays,
corporate travel, group tours and individual bookings. It connects lead capture, conversations,
supplier and competitor price snapshots, deterministic pricing, quotes and PDFs, human approvals,
payments recording, booking orchestration, GST billing, travel documents, support, post-trip
loyalty, marketing, analytics and operational monitoring in one auditable system.

**Design principle:** the system drafts, calculates and records; people decide and act. Pricing,
tax, margin and totals are plain deterministic integer-paise code with no LLM calls. Moving money,
ticketing/booking confirmation, cancellations/refunds, below-floor prices, new campaign audiences,
ad budget increases, testimonials, tax filings and customer-data deletion always require a human.

## Architecture at a glance

| Layer | Technology | Location |
|---|---|---|
| API and domain services | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2, Celery, Redis | `src/travelos/` |
| Database | PostgreSQL 16 (encrypted PII columns, append-only audit/ledger/approval history) | `migrations/` |
| Staff dashboard | Next.js 16, TypeScript strict, server components and server actions | `web/dashboard/` |
| Public website | Next.js 16, consent-gated analytics, no invented prices or brand copy | `web/site/` |
| Synthetic fixtures and eval gold sets | Seeded, reproducible JSONL and schemas | `data/`, `prompts/` |

Every outbound channel, scraper, ad account and social account has an operator kill switch and an
audited owner flag, both **OFF by default**. `MODE=test` (default) uses synthetic data only;
`MODE=shadow` runs the full pipeline with nothing sent; `MODE=live` refuses to start without
`LIVE_CONFIRMED=yes`, required credentials and a complete recorded go-live checklist
(`docs/PILOT_GO_LIVE.md`).

## Features

- **Inquiries and CRM**: consent records, keyed contact fingerprints, encrypted PII, idempotent
  import, guarded customer merge/undo, unified conversation timeline and deterministic RFM/lead
  scoring from recorded facts only.
- **Channels**: web form, email, WhatsApp, SMS, phone logs, Instagram, Facebook, Google Business
  Profile and mock adapters. Inbound text is untrusted data, never instructions.
- **Quotes and pricing**: supplier/competitor snapshots, exact FX/rounding/margin/tax primitives,
  `NEEDS_CONFIG` when owner rules are absent, append-only calculations and quote revisions, PDF
  documents, expiring token-only customer links and two-step send approval.
- **Transactions (mock foundation)**: payment schedules and HMAC-verified webhook recording,
  booking orchestration with LOCKED human confirmation, gapless invoice numbering, append-only
  ledger, credit notes and human-recorded supplier funding. The system never moves money.
- **Operations and growth**: support KB grounding, disruption/complaint escalation, post-trip
  feedback and consent-gated testimonials, consent-filtered audiences, approval-gated content,
  social publishing, SEO fact-checking, paid-ad caps, digest traces, manager sweeps, mock
  accounting/backup/deploy ports, rate limiting, encryption verification and DPDP export/erasure.
- **Rollout tooling**: 30-day shadow intake/feedback/weekly report (`/shadow`) and live pilot
  readiness, staged channel enablement and 14-day monitoring (`/pilot`).

## Quickstart with Docker

Docker Desktop (with the WSL 2 backend on Windows) is sufficient; `make` is optional.
```sh
cp .env.example .env
# Required even in test mode: customer PII is encrypted at rest. Generate once
# and keep it — changing the key makes existing ciphertext unreadable.
python -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
# paste the result into .env as ENCRYPTION_KEY=...

make up        # or: docker compose up -d --build
docker compose run --rm api python -m travelos.admin.seed
# There is no sign-up screen yet; create a login and note the printed password:
docker compose run --rm api python -m travelos.admin.create_user \
  --email owner@travelos.test --role owner
curl http://localhost:8000/health
curl http://localhost:8000/ready
# dashboard http://localhost:3000 · mailpit http://localhost:8025 · API docs http://localhost:8000/docs
```
`docker compose up` runs a one-shot `migrate` service (`alembic upgrade head`) before the API
starts. Seeding is a separate step; without it the database has no policies or synthetic CRM rows.
`make seed` does the same from a host venv.

Owner and admin logins require TOTP: after the password step returns `403 mfa_enrollment_required`,
call `POST /auth/mfa/enroll` with the same credentials, add the returned `otpauth_uri` to an
authenticator app, then log in with the current code. `--role agent` needs no MFA.

Notes: `/ready` currently checks configuration loading (not Postgres/Redis connectivity), and
`create_user` refuses any mode except `test`. MinIO is an optional profile
(`docker compose --profile storage up`) and is unused today. On low-memory machines, build the two
images sequentially (`docker compose build api`, then `docker compose build web`). Reset volumes
with `docker compose down -v`, then `make up` and re-seed.

Local ports: API `8000`, dashboard `3000` (Playwright `3100`), public site `3200` (Playwright
`3201`, Lighthouse `3202`).

## Install as a Python package

TravelOS is also a typed, MIT-licensed Python 3.12 package with bundled prompts, schemas,
synthetic fixtures, example config and migrations:
```sh
python -m pip wheel . --no-deps -w dist
python -m venv .venv
.venv\Scripts\python -m pip install dist/travelos-*.whl
travelos --version
travelos eval
travelos serve
```
```python
from travelos import Mode, Settings, create_app, resource_path

app = create_app(Settings(_env_file=None, mode=Mode.TEST))
print(resource_path("prompts/inquiry_parser.md"))
```
Place `config/business_rules.yaml`, `prompts/` or `data/` in your working directory to override
bundled resources. See [docs/PACKAGING.md](docs/PACKAGING.md) for the CLI, PEP 561 typing,
migrations from an installed wheel and owner-gated PyPI publishing.

## Quickstart without Docker

Python 3.12 is enough for the backend checks; Node 22+ is needed for the web apps.
```sh
python -m venv .venv
# Windows:
.venv\Scripts\pip install -e ".[dev]"
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m travelos.eval.runner
.venv\Scripts\ruff check .
.venv\Scripts\ruff format --check .
.venv\Scripts\mypy src
# Linux/macOS: source .venv/bin/activate, then pip install -e ".[dev]" and make check
```
On Windows without GNU Make, run the underlying commands directly (`python -m pytest`, `ruff`,
`mypy`, `npm run ...`); `make up` still requires Docker Desktop. Pre-commit hooks
(`ruff`, `ruff-format`, `mypy`, YAML/JSON/private-key checks) can be enabled with
`pre-commit install`.

## Configuration and checks

Copy `.env.example` to `.env`; every value there is local or synthetic. Secrets belong in an
approved secret store, never in Git. Key modes and settings:

| Variable | Purpose |
|---|---|
| `MODE` | `test` (default, synthetic only), `shadow` (no sends), `live` (owner-confirmed, guarded) |
| `LIVE_CONFIRMED` | Must be `yes` before `MODE=live` will start; keep `no` elsewhere |
| `ENCRYPTION_KEY` | 32-byte URL-safe base64 key for field encryption; required even in test mode |
| `KILL_SWITCHES__<NAME>` | Operator-level OFF-by-default switch for each outbound/portal capability |
| `RETENTION_*_DAYS` | Owner-supplied retention periods; retention purges nothing while unset |

`make check` runs lint, `mypy --strict` and the full pytest suite; `make eval` runs the eval gates.
Web checks: `make web-check`, `make web-e2e`, `make web-e2e-flows`, `make site-check`,
`make site-e2e`, `make site-lighthouse`. Security/privacy checks: `make security-scan`
(tracked-file secret/PII scan, never reads `.env`), `make encryption-check`,
`make red-team`, `make privacy-retention` (fails closed with `NEEDS_CONFIG`). `make logs` follows
the stack; `make down` stops it. CI runs all of these on every push to `main` and pull request.

## Demo path

`python -m travelos.replay.cli --count 20 --output-dir <dir>` turns synthetic inquiries into real
quote PDFs (Chromium or WeasyPrint); `python -m travelos.shadow.cli --replay-report <report.json>`
diffs synthetic staff quotes against them. The staff dashboard, public site and owner-gated SEO/ad
pipelines are demonstrable with fixtures. Real TBO/Riya, Meta, Google Ads and Search Console
integrations arrive only after the owner supplies official docs, authorized accounts and
credentials.

## Roadmap and what to do next

Tasks 001–040 delivered the full foundation, application modules, safety controls, shadow-run
tooling and live pilot readiness guards. The remaining work is owner-driven, not code:

1. **Business rules**: interview owner/accountant with `docs/11_BUSINESS_RULES_INTERVIEW.md` and
   fill `config/business_rules.yaml` from the example; collect 20 anonymised past quotes,
   10 invoices and the master Excel/tax workbook layout.
2. **Accounts and legal**: request supplier sandbox access (`docs/04_INTEGRATIONS.md`), start Meta
   Business verification/WhatsApp and a payment gateway, inventory existing customer lists and
   consent evidence, and choose a no-training LLM provider for real data.
3. **Brand and channels**: supply the public-site domain, logo, approved copy, licensed imagery,
   production `API_BASE_URL`, Search Console/GBP/Meta access, ad developer tokens and absolute
   billing caps.
4. **Privacy and retention**: confirm retention periods, erasure policy and counsel/CA review
   items in `docs/07_SECURITY_COMPLIANCE.md`; retention stays fail-closed until supplied.
5. **Shadow run**: run 30 days in `MODE=shadow`, copy real inquiries into `/shadow`, record staff
   feedback, review weekly reports and have the owner sign go/no-go.
6. **Pilot**: sign the go-live checklist (`docs/PILOT_GO_LIVE.md`), rehearse rollback
   (`docs/PILOT_ROLLBACK_PLAN.md`), complete staff training (`docs/STAFF_TRAINING.md`), start a
   narrow `MODE=live` pilot with all customer-facing actions at A1, and review the first two weeks
   at `/pilot` before widening scope.

See `docs/10_ROADMAP.md`, `docs/BACKLOG.md` and `tasks/INDEX.md` for the full plan and open items.

## Documentation

- `docs/00_VISION.md`, `docs/01_REQUIREMENTS.md`, `docs/02_ARCHITECTURE.md`, `docs/03_DATABASE.md`
- `docs/04_INTEGRATIONS.md`, `docs/05_APPROVAL_MATRIX.md`, `docs/06_PRICING.md`
- `docs/07_SECURITY_COMPLIANCE.md`, `docs/THREAT_MODEL.md`, `docs/runbooks/`
- `docs/08_TESTING_EVAL.md`, `docs/09_CODING_STANDARDS.md`, `docs/10_ROADMAP.md`
- `docs/PILOT_GO_LIVE.md`, `docs/PILOT_ROLLBACK_PLAN.md`, `docs/STAFF_TRAINING.md`, `docs/PACKAGING.md`
- `docs/DECISIONS.md`, `docs/BACKLOG.md`, `CHANGELOG.md`

## Human approvals

See `docs/05_APPROVAL_MATRIX.md`. Always human: moving money, booking/ticketing confirmation,
cancellations/refunds, below-floor prices, new campaign audiences, ad budget increases,
testimonials, tax filing and customer-data deletion. Other customer-facing actions start at A1
("AI drafts, human approves") and can only graduate on owner-approved measured evidence.

## Open source & community

Licensed under [MIT](LICENSE). Contributions are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md),
follow the [Code of Conduct](CODE_OF_CONDUCT.md), and see [CHANGELOG.md](CHANGELOG.md) for release
history. Report security vulnerabilities privately as described in [SECURITY.md](SECURITY.md) —
never in a public issue. Dependabot proposes weekly dependency updates; all changes still require
review and green CI.

## Repository layout

```text
src/travelos/<module>/   domain + services + adapters + api; integrations are mocks until owner access
web/dashboard/           staff app (approvals, inbox, controls, ads, analytics, shadow run, pilot)
web/site/                public site (placeholder copy, inquiry form, consent, SEO content)
migrations/              Alembic revisions (currently through 0050)
prompts/                 versioned prompt files with JSON Schemas
data/                    synthetic fixtures and eval gold sets only
config/                  business_rules.example.yaml
docs/                    architecture, compliance, runbooks, decisions, backlog
tasks/                   delivery task index and task files
tests/                   unit, integration, contract, eval and e2e suites
```
