# TravelOS

[![CI](https://github.com/ogsui/travelos/actions/workflows/ci.yml/badge.svg)](https://github.com/ogsui/travelos/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/ogsui/travelos?label=release)](https://github.com/ogsui/travelos/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)
[![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-d7ff64.svg)](https://docs.astral.sh/ruff/)

TravelOS is an AI-assisted operating system for a travel agency: lead capture, WhatsApp/email
conversations, supplier and competitor price snapshots, deterministic pricing, quotes and PDFs,
human approvals, payment recording, booking orchestration, GST billing, travel documents, support,
post-trip loyalty, marketing, analytics and operational monitoring.

It is an installable, typed Python package with a FastAPI service, a staff dashboard and a public
site. **People decide and act; the system drafts, calculates and records.** Prices, margins, taxes
and totals are deterministic integer-paise code with no LLM calls; moving money, ticket/booking
confirmation, cancellations/refunds, below-floor prices, new campaign audiences, ad budget
increases, testimonials, tax filings and customer-data deletion always require a human.

## Install

Python 3.12+ is required. Install a released wheel or sdist from
[GitHub Releases](https://github.com/ogsui/travelos/releases), or build from source:
```sh
python -m venv .venv
.venv\Scripts\python -m pip install dist/travelos-*.whl   # Linux/macOS: .venv/bin/pip ...
# or from a checkout:
.venv\Scripts\python -m pip install -e ".[dev]"
travelos --version
travelos eval
```
Optional extras: `travelos[pdf]` (WeasyPrint) and `travelos[dev]` (pytest, ruff, mypy, pre-commit).

```python
from travelos import Mode, Settings, TravelOSClient, create_app, resource_path

app = create_app(Settings(_env_file=None, mode=Mode.TEST))
print(resource_path("prompts/inquiry_parser.md"))

with TravelOSClient("https://api.example.test") as client:
    client.login("owner@example.test", "synthetic-password-42", totp_code="123456")
    print(client.list_approvals(status="pending"))
```
`travelos routes` lists every API route, `travelos status` prints mode/flags,
`travelos api-reference --check` verifies [`docs/API_REFERENCE.md`](docs/API_REFERENCE.md), and
`travelos sbom` generates a CycloneDX SBOM attached to releases.
The wheel bundles prompts, JSON Schemas, synthetic/eval fixtures, example config and Alembic
migrations. Owner files in your working directory (`config/business_rules.yaml`, `prompts/`, `data/`)
override bundled defaults. A container image is published to GitHub Packages
(`ghcr.io/ogsui/travelos:v0.0.1`, version name **Blueprint**). See [docs/PACKAGING.md](docs/PACKAGING.md) for the CLI, PEP 561
typing, migrations and publishing details.

## Quickstart with Docker

Docker Desktop (WSL 2 backend on Windows) is sufficient; `make` is optional.
```sh
cp .env.example .env
# Required even in test mode: customer PII is encrypted at rest. Generate once
# and keep it — changing the key makes existing ciphertext unreadable.
python -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
# paste the result into .env as ENCRYPTION_KEY=...

make up        # or: docker compose up -d --build
docker compose run --rm api python -m travelos.admin.seed
docker compose run --rm api python -m travelos.admin.create_user \
  --email owner@travelos.test --role owner
curl http://localhost:8000/health
curl http://localhost:8000/ready
# dashboard http://localhost:3000 · mailpit http://localhost:8025 · API docs http://localhost:8000/docs
```
`docker compose up` runs a one-shot `migrate` service (`alembic upgrade head`) before the API
starts. Seeding is separate; without it there are no policies or synthetic CRM rows (`make seed`
does the same from a host venv). Owner/admin logins require TOTP: after `403 mfa_enrollment_required`,
call `POST /auth/mfa/enroll`, add the returned `otpauth_uri` to an authenticator app and log in with
the current code. `--role agent` needs no MFA.

Caveats: `/ready` checks configuration loading (not Postgres/Redis connectivity), `create_user`
refuses any mode except `test`, and MinIO is an optional profile
(`docker compose --profile storage up`). On low-memory machines build the images sequentially.
Reset with `docker compose down -v`, then `make up` and re-seed.
Ports: API `8000`, dashboard `3000` (Playwright `3100`), public site `3200` (Playwright `3201`,
Lighthouse `3202`).

## Modes and safety

| Mode | Behaviour |
|---|---|
| `test` (default) | Synthetic data only; no real customer data, sends or money movement |
| `shadow` | Real inquiries copied in read-only; full pipeline runs, **nothing is sent** |
| `live` | Refuses to start without `LIVE_CONFIRMED=yes`, required settings and a complete signed go-live checklist |

Every outbound channel, scraper, ad account and social account has an operator kill switch and an
audited owner flag, both **OFF by default**. Encrypted PII is redacted in logs and prompts; audit,
ledger, approval and go/no-go history is append-only. Provider-dependent integrations are mocks or
fail-closed ports until official docs, authorized accounts and credentials are supplied. Retention
periods are unset by default (`NEEDS_CONFIG`), and pricing rules are placeholder until owner and
accountant sign-off.

## Features

- **CRM & channels**: consent records, keyed contact fingerprints, encrypted PII, idempotent import,
  guarded customer merge/undo, unified timeline, deterministic RFM/lead scoring, web-form, email,
  WhatsApp, SMS, phone, Instagram, Facebook, Google Business Profile and mock adapters.
- **Pricing & quotes**: supplier/competitor snapshots, exact FX/rounding/margin/tax primitives,
  `NEEDS_CONFIG` when rules are absent, append-only calculations/revisions, PDF documents,
  token-only expiring links and two-step send approval.
- **Transactions & documents (mock foundation)**: payment schedules, HMAC webhook recording,
  booking orchestration with LOCKED human confirmation, gapless invoice numbering, append-only
  ledger, credit notes, human-recorded supplier funding, consistency-checked bundles and portal
  links. The system never moves money.
- **Operations & growth**: support KB grounding, disruption/complaint escalation, consent-gated
  testimonials, consent-filtered audiences, approval-gated content/social/SEO/ads, traced digests,
  manager sweeps, mock accounting/backup/deploy ports, rate limiting, encryption verification,
  DPDP export/erasure and incident runbooks.
- **Rollout**: 30-day shadow intake/feedback/weekly reports (`/shadow`) and live pilot readiness,
  staged channel enablement and 14-day monitoring (`/pilot`).

## Development

```sh
ruff check . && ruff format --check . && mypy src && pytest -q
python -m travelos.eval.runner
python -m travelos.security.scan
# Web apps (Node 22+):
npm --prefix web/dashboard run lint && npm --prefix web/dashboard run test && npm --prefix web/dashboard run build
npm --prefix web/site run lint && npm --prefix web/site run test && npm --prefix web/site run build
```
`GET /ready` checks PostgreSQL/Redis liveness in live mode before the go-live gates, and `GET /metrics` exposes unlabelled integer HTTP counters for Prometheus scrapes.
`travelos db-check` verifies the migration roundtrip and encryption at rest on an embedded
PostgreSQL server, `travelos reliability-check --check` verifies the committed synthetic
failure-injection baseline,
and `travelos eval.runner --reliability-report ... --replay-report ...` turns the Reliability and
Speed gates into measured gates (see `docs/08_TESTING_EVAL.md`).

`make check` (lint + `mypy --strict` + full pytest), `make eval`, `make web-check`, `make web-e2e`,
`make web-e2e-flows`, `make site-check`, `make site-e2e`, `make site-lighthouse`, `make security-scan`
and `make encryption-check` are available on Unix; on Windows without GNU Make run the underlying
commands directly. Enable pre-commit hooks with `pre-commit install`.

CI verifies Python lint/typecheck/tests + eval, dashboard and public-site checks (including
Lighthouse), secret/PII + npm audits, and a clean-venv wheel installation smoke test from outside
the checkout.

## Documentation

| Area | Docs |
|---|---|
| Vision, requirements, architecture, database, integrations | `docs/00_VISION.md` … `docs/04_INTEGRATIONS.md` |
| Approvals, pricing, security, compliance, runbooks | `docs/05_APPROVAL_MATRIX.md`, `docs/06_PRICING.md`, `docs/07_SECURITY_COMPLIANCE.md`, `docs/THREAT_MODEL.md`, `docs/runbooks/` |
| Testing, coding standards, roadmap, interview | `docs/08_TESTING_EVAL.md`, `docs/09_CODING_STANDARDS.md`, `docs/10_ROADMAP.md`, `docs/11_BUSINESS_RULES_INTERVIEW.md` |
| Rollout & packaging | `docs/PILOT_GO_LIVE.md`, `docs/PILOT_ROLLBACK_PLAN.md`, `docs/STAFF_TRAINING.md`, `docs/PACKAGING.md`, `docs/API_REFERENCE.md` |
| Decisions, backlog, changelog | `docs/DECISIONS.md`, `docs/BACKLOG.md`, `CHANGELOG.md` |

## Roadmap and owner gates

Tasks 001–040 delivered the platform, safety controls, shadow-run tooling and live pilot guards.
The remaining work is owner-driven:

1. **Business rules**: use `docs/11_BUSINESS_RULES_INTERVIEW.md` to fill
   `config/business_rules.yaml`; collect 20 anonymised past quotes, 10 invoices and the master
   Excel/tax workbook layout.
2. **Accounts and legal**: supplier sandbox access, payment gateway, Meta/WhatsApp, GBP, Search
   Console, ad tokens with absolute billing caps, a no-training LLM provider, domain/logo/approved
   copy and production `API_BASE_URL`.
3. **Privacy**: confirm retention periods, erasure policy and counsel/CA review items
   (`docs/07_SECURITY_COMPLIANCE.md`); retention stays fail-closed until supplied.
4. **Shadow**: run 30 days in `MODE=shadow`, copy real inquiries into `/shadow`, log staff feedback,
   review weekly reports and sign go/no-go.
5. **Pilot**: sign `docs/PILOT_GO_LIVE.md`, rehearse `docs/PILOT_ROLLBACK_PLAN.md`, complete
   `docs/STAFF_TRAINING.md`, start a narrow `MODE=live` pilot at A1 and review two weeks at `/pilot`.

## Human approvals

See `docs/05_APPROVAL_MATRIX.md`. Always human: moving money, booking/ticketing confirmation,
cancellations/refunds, below-floor prices, new campaign audiences, ad budget increases,
testimonials, tax filing and customer-data deletion. Other customer-facing actions start at A1
("AI drafts, human approves") and can only graduate on owner-approved measured evidence.

## Contributing, security & licence

Licensed under [MIT](LICENSE). Contributions are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md)
and follow the [Code of Conduct](CODE_OF_CONDUCT.md). Report vulnerabilities privately per
[SECURITY.md](SECURITY.md) — never in a public issue. Release history is in [CHANGELOG.md](CHANGELOG.md).
Dependabot proposes weekly dependency updates; all changes require review and green CI.

## Repository layout

```text
src/travelos/<module>/   domain + services + adapters + api; integrations are mocks until owner access
web/dashboard/           staff app (approvals, inbox, controls, ads, analytics, shadow run, pilot, operations)
web/site/                public site (placeholder copy, inquiry form, consent, SEO content)
migrations/              Alembic revisions (currently through 0050)
prompts/                 versioned prompt files with JSON Schemas
data/                    synthetic fixtures and eval gold sets only
config/                  business_rules.example.yaml, placeholder business_rules.yaml
docs/                    architecture, compliance, runbooks, decisions, backlog
tasks/                   delivery task index and task files
tests/                   unit, integration, contract, eval and e2e suites
```
