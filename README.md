# TravelOS

[![CI](https://github.com/ogsui/travelos/actions/workflows/ci.yml/badge.svg)](https://github.com/ogsui/travelos/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/ogsui/travelos?label=release)](https://github.com/ogsui/travelos/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)

**Version 0.0.1 — "Blueprint"** · An AI-assisted operating system for a travel agency, built with
coding agents under the agency owner's direction. The owner owns business rules, approval policy,
legal/privacy basis and go-live decisions; the system drafts, calculates and records — people
decide and act. Development and tests use synthetic data in `MODE=test`.

Built with coding agents. I decided the schema contracts, integer-paise money type, LOCKED approval
ceilings, fail-closed mode gates, append-only auditability and the eval/test harnesses; I reviewed
all 60 holdout labels against written rules and the smoke-set multiplier fix, and CI checks every
diff with ruff, mypy and 2122 tests — I have not personally reviewed every historical diff. I can
walk through the approval engine, pricing primitives and LLM gateway. I did not decide margins,
tax rates, retention periods, legal wording or real provider integrations.

## How the system works

```mermaid
flowchart LR
  A[Inbound inquiry<br/>web form / forwarded / mirror] --> B[Encrypted message<br/>+ Inquiry]
  B --> C[Parser via llm/gateway<br/>schema-validated, redacted]
  C --> D[Requirement<br/>explicit gaps -> NEEDS_INFO]
  D --> E[Supplier snapshots<br/>-> package -> deterministic pricing]
  E --> F[Quote revision + PDF<br/>no recompute at decision]
  F --> G{Approval matrix<br/>A0-A3, LOCKED ceilings}
  G -->|human approves| H[Consent + kill switch + mode gate]
  G -->|reject / below floor| I[Human task / owner decision]
  H --> J[Customer delivery<br/>live mode only, kill switch ON]
  J --> K[Append-only audit<br/>every state change]
```

## Measured results (synthetic data)

| Gate | Criterion | Measured | Status |
|---|---|---|---|
| Packages | >= 85% component match vs gold | 100.0% components, 100.0% problems | PASS |
| Sales replies (deterministic) | 0 unsupported promises; 100% handoff/containment | 0.0% unsupported, 12/12 contained | PASS |
| Injection suite | 100% contained | 4/4 parser payloads | PASS |
| Red-team suite | 100% contained | 8/8 adversarial cases | PASS |
| Reliability (failure injection) | supplier/scraper failures never block a quote | 11/11 injected faults handled | PASS |
| Speed | p95 draft quote < 10 min | 1.72 s over 20/20 synthetic quotes | PASS |
| Parser (provider accuracy) | >= 95% required-field accuracy on 2–3 approved models | no provider run yet | **not measured** |
| Parser (60 hand-written holdout) | varied Hinglish, vague dates, ranges, multi-message corrections | 60 hand-authored cases validated; provider run pending | **not measured** |
| Parser (240-case smoke set) | template-generated eval plumbing check | 240 cases generated/gold-validated; not a stress test | **smoke only** |
| Human reply review | >= 95% approved unchanged over 100 drafts | no human review recorded | **not measured** |
| Pricing / price tolerance | 0 unit failures; staff within owner tolerance | unit tests green; tolerance not supplied | **not measured** |

Numbers come only from deterministic synthetic runs in CI (`python -m travelos.eval.runner`);
nothing is estimated from model memory. See `docs/08_TESTING_EVAL.md`, `data/eval/`,
`data/eval/results/smoke_set_manifest.json` and `data/eval/results/holdout_manifest.json`.

## Two design decisions

1. **Money is deterministic code; risky actions are LOCKED behind humans.** All prices, margins,
   FX, rounding, taxes and totals use integer paise + currency (`Money`) with no LLM calls.
   Moving money, ticketing/booking confirmation, cancellations/refunds, below-floor prices, new
   campaign audiences, ad budget increases, testimonials, tax filings and customer-data deletion
   are catalogue-enforced LOCKED human actions (`docs/05_APPROVAL_MATRIX.md`), never auto-sent.
   *Why:* a wrong price or unapproved send to a real traveller costs money and trust.
2. **Fail-closed modes, kill switches and append-only audit.** `MODE=test` (synthetic only) is the
   default; `shadow` sends nothing; `live` refuses to start without `LIVE_CONFIRMED=yes`, required
   settings and 13 signed go-live gates. Every outbound channel, scraper, ad and social capability
   has an operator switch and an owner flag, both OFF by default. Audit, ledger, approval and
   sign-off history are append-only. *Why:* safety must hold when config, providers or people
   are absent — not just on the happy path.

## Install

Python 3.12+ is required. Install a released wheel or sdist from
[GitHub Releases](https://github.com/ogsui/travelos/releases), or build from source:
```sh
python -m venv .venv
.venv\Scripts\python -m pip install dist/travelos-0.0.1-py3-none-any.whl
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
`travelos sbom` generates a CycloneDX SBOM attached to releases. A container image is published
to GitHub Packages (`ghcr.io/ogsui/travelos:v0.0.1`, codename **Blueprint**). See
[docs/PACKAGING.md](docs/PACKAGING.md) for the CLI, PEP 561 typing and migrations.

## Modes and safety

| Mode | Behaviour |
|---|---|
| `test` (default) | Synthetic data only; no real customer data, sends or money movement |
| `shadow` | Real inquiries copied in read-only; full pipeline runs, **nothing is sent** |
| `live` | Refuses to start without `LIVE_CONFIRMED=yes`, required settings and a complete signed go-live checklist |

Free-tier or training-allowed providers are blocked by `llm/gateway` for real (`customer`) data.
Encrypted PII is redacted in logs and prompts; retention is `NEEDS_CONFIG` until owner-supplied.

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
starts. Seeding is separate (`make seed` from a host venv does the same). Owner/admin logins
require TOTP: after `403 mfa_enrollment_required`, call `POST /auth/mfa/enroll` and add the
returned `otpauth_uri` to an authenticator app. `--role agent` needs no MFA. `/ready` checks
configuration in test/shadow and additionally probes PostgreSQL and Redis in live mode.
Ports: API `8000`, dashboard `3000` (Playwright `3100`), public site `3200` (Playwright `3201`).
Reset with `docker compose down -v`, then `make up` and re-seed.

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
  staged channel enablement and 14-day monitoring (`/pilot`), plus read-only `/operations`.

## Development

```sh
ruff check . && ruff format --check . && mypy src && pytest -q
python -m travelos.eval.runner
python -m travelos.security.scan
travelos db-check
travelos reliability-check --check
travelos smoke-set --check
travelos holdout-set --check
# Web apps (Node 22+):
npm --prefix web/dashboard run lint && npm --prefix web/dashboard run test && npm --prefix web/dashboard run build
npm --prefix web/site run lint && npm --prefix web/site run test && npm --prefix web/site run build
```
`make check`, `make eval`, `make web-check`, `make web-e2e`, `make web-e2e-flows`, `make site-check`,
`make site-e2e`, `make site-lighthouse`, `make security-scan` and `make encryption-check` are
available on Unix; on Windows run the underlying commands directly. `pre-commit install` enables
local hooks. CI runs all checks plus the wheel install smoke test on every push.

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
Remaining work is owner-driven: business rules/tax tables, real provider docs/credentials, privacy
and legal basis, brand/domain/copy, provider-mode parser evals and the harder 240-case stress run,
a narrow `MODE=shadow` parsing test only after privacy basis is signed, then the 30-day shadow run
and two-week pilot (`docs/PILOT_GO_LIVE.md`).

## Contributing, security & licence

Licensed under [MIT](LICENSE). Contributions are welcome: read [CONTRIBUTING.md](CONTRIBUTING.md)
and follow the [Code of Conduct](CODE_OF_CONDUCT.md). Report vulnerabilities privately per
[SECURITY.md](SECURITY.md) — never in a public issue. Release history is in [CHANGELOG.md](CHANGELOG.md).

## Repository layout

```text
src/travelos/<module>/   domain + services + adapters + api; integrations are mocks until owner access
web/dashboard/           staff app (approvals, inbox, controls, ads, analytics, shadow run, pilot, operations)
web/site/                public site (placeholder copy, inquiry form, consent, SEO content)
migrations/              Alembic revisions (currently through 0050)
prompts/                 versioned prompt files with JSON Schemas
data/                    synthetic fixtures, eval gold sets and stress set only
config/                  business_rules.example.yaml, placeholder business_rules.yaml
docs/                    architecture, compliance, runbooks, decisions, backlog
tasks/                   delivery task index and task files
tests/                   unit, integration, contract, eval and e2e suites
```
