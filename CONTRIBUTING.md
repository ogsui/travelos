# Contributing to TravelOS

Thanks for helping improve TravelOS. This project handles real travel-agency operations, so safety
and auditability come before convenience.

## Ground rules
- **Synthetic data only in development.** `MODE=test` is the default; never commit real customer
  data, credentials or `.env` files. Obviously fake fixtures live in `data/synthetic/`.
- **One task/slice at a time.** Work from `tasks/INDEX.md` and `AGENTS.md`. Do not mix unrelated
  fixes into a task diff; record them in `docs/BACKLOG.md` instead.
- **Tests first, then implementation.** Run the checks for the area you touched:
  `make check` (`ruff check .`, `ruff format --check .`, `mypy src`, full `pytest -q`),
  `make eval`, and for web changes `make web-check` and `make web-e2e` / `make web-e2e-flows`.
  Windows without GNU Make: run the underlying `.venv\Scripts\python -m pytest`, `ruff`, `mypy`
  and `npm run ...` commands directly.
- **Never change safety invariants implicitly.** Money is integer paise + currency in deterministic
  code; LLM calls go through `llm/gateway` with redaction and versioned prompts; every outbound
  channel, scraper, ad and social capability has a kill switch defaulting OFF; LOCKED actions in
  `docs/05_APPROVAL_MATRIX.md` cannot be automated away. Ask the owner before touching money, tax,
  margins, cancellation policy, consent, retention, the approval matrix or dependencies with an
  unclear licence.
- **Update docs with code.** Architecture, database, integrations, approval matrix, security,
  testing/eval, backlog, decisions and READMEs must stay accurate in the same commit.

## Local setup
```sh
python -m venv .venv
.venv\Scripts\pip install -e ".[dev]"        # Linux/macOS: source .venv/bin/activate
cp .env.example .env                         # generate a local ENCRYPTION_KEY; never commit .env
.venv\Scripts\python -m pytest -q
```
Docker stack: `make up`, then `docker compose run --rm api python -m travelos.admin.seed` and
`docker compose run --rm api python -m travelos.admin.create_user --email owner@travelos.test --role owner`.

Pre-commit hooks (`ruff`, `ruff-format`, `mypy`, YAML/JSON/private-key checks):
```sh
pre-commit install
```

## Pull requests
- One logical change per PR; reference the task number (`task-NNN: summary` commit style) and
  include what changed, decisions made and why, anything uncertain, how to run it, and what a human
  should review.
- Confirm CI is green (Python, dashboard, public site, secret/PII + dependency scan).
- Do not open PRs that enable live mode, real integrations or real customer data without owner
  sign-off. Report vulnerabilities privately as described in `SECURITY.md`.
- By contributing you agree that your contribution is licensed under the project's MIT `LICENSE`.
