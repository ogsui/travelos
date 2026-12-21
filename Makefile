SHELL := /bin/sh
PYTHON ?= python
COMPOSE ?= docker compose

.DEFAULT_GOAL := help

.PHONY: help up down build logs seed test test-unit test-integration lint format typecheck check eval eval-inquiry eval-sales web-install web-check web-e2e web-e2e-flows site-install site-check site-e2e site-lighthouse seo-refresh analytics-digest manager-run accounting-export ops-check security-scan encryption-check red-team privacy-retention replay shadow

help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

up: ## Build and start the full local stack (Docker)
	$(COMPOSE) up -d --build

down: ## Stop the local stack
	$(COMPOSE) down

build: ## Build container images
	$(COMPOSE) build

logs: ## Follow logs from all services
	$(COMPOSE) logs -f

seed: ## Generate and load synthetic data (set SYNTHETIC_SEED to change it)
	$(PYTHON) -m travelos.admin.seed

test: ## Run all tests
	$(PYTHON) -m pytest

test-unit: ## Run unit tests only
	$(PYTHON) -m pytest tests/unit

test-integration: ## Run integration tests only
	$(PYTHON) -m pytest tests/integration -m integration

lint: ## Lint and format-check Python
	ruff check .
	ruff format --check .

format: ## Auto-format and auto-fix Python
	ruff format .
	ruff check --fix .

typecheck: ## Run mypy in strict mode
	mypy src

check: lint typecheck test ## The gate: lint + typecheck + tests

eval: ## Run LLM/quality evals and the unified gate report
	$(PYTHON) -m pytest tests/eval -m eval
	$(PYTHON) -m travelos.eval.runner

eval-inquiry: ## Run the inquiry-parser eval (fake plumbing; add MODE/args for provider)
	$(PYTHON) -m travelos.inquiry.eval --mode fake

replay: ## Replay 20 synthetic inquiries into PDFs (test mode, synthetic config)
	$(PYTHON) -m travelos.replay.cli --count 20 --output-dir data/replay

shadow: ## Compare synthetic staff quotes with a replay report (human review pending)
	$(PYTHON) -m travelos.shadow.cli --replay-report data/replay/replay_report.json --output-dir data/shadow

eval-sales: ## Run the sales-reply rubric and injection eval (deterministic)
	$(PYTHON) -m travelos.conversation.eval

web-install: ## Install dashboard dependencies
	cd web/dashboard && npm install

web-check: ## Lint, test, typecheck and build the dashboard
	cd web/dashboard && npm run lint && npm run typecheck && npm run test && npm run build

web-e2e: ## Run the dashboard Playwright suite (installs Chromium once)
	cd web/dashboard && npx playwright install chromium && npm run e2e

web-e2e-flows: ## Run the full approve/reject/draft/escalate browser suite against the mock API
	cd web/dashboard && npx playwright install chromium && npm run e2e:flows

site-install: ## Install public site dependencies
	cd web/site && npm install

site-check: ## Lint, typecheck, test and build the public site
	cd web/site && npm run lint && npm run typecheck && npm run test && npm run build

site-e2e: ## Run the public site Playwright suite (browser + accessibility)
	cd web/site && npx playwright install chromium && npm run e2e

site-lighthouse: ## Run the public site Lighthouse budget (>=90 perf, a11y, SEO)
	cd web/site && npx playwright install chromium && npm run lighthouse

seo-refresh: ## Create human tasks for SEO pages due for review
	$(PYTHON) -m travelos.seo.refresh_cli

analytics-digest: ## Build a traced weekly digest (pass ARGS="--owner-user-id ... --min-margin-bps ... --min-repeat-bps ...")
	$(PYTHON) -m travelos.analytics.digest_cli $(ARGS)

manager-run: ## Run SLA/DLQ/graduation sweep (pass ARGS="--max-stuck-age-minutes N")
	$(PYTHON) -m travelos.manager.cli $(ARGS)

accounting-export: ## Mock accounting pack + reconciliation (pass ARGS="--owner-user-id ... --period YYYY-MM --mock-exporter")
	$(PYTHON) -m travelos.accounting.cli $(ARGS)

ops-check: ## Ops alerts/backups/rehearsals (pass ARGS="alerts --queue-depth N ... | restore-drill --mock --snapshot-name X | rollback --mock --plan-key K --role owner")
	$(PYTHON) -m travelos.observability.cli $(ARGS)

security-scan: ## Scan tracked files for secrets and PII (never reads .env)
	$(PYTHON) -m travelos.security.scan

encryption-check: ## Verify encrypted fields are ciphertext at rest (pass ARGS="--database-url ...")
	$(PYTHON) -m travelos.security.encryption_check $(ARGS)

red-team: ## Run the deterministic injection/PII-fishing red-team suite
	$(PYTHON) -m travelos.security.red_team

privacy-retention: ## Purge rows past owner-configured retention (fails closed if unset)
	$(PYTHON) -m travelos.privacy.cli retention

