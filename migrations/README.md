# Migrations

Alembic revisions live here. Local stack upgrades to `head` automatically before
the API starts (`docker compose up`); from a host venv use `alembic upgrade head`.
The current head is `0043` (lead consent claims and identity-match suggestions).

Rules for every migration:

- Backwards compatible: expand → migrate → contract.
- Never edit an applied migration; add a new one with the correct `down_revision`.
- Money columns are `*_paise BIGINT` plus a `currency CHAR(3)`; `Float`/`Numeric`
  money columns are forbidden by the test suite.
- Append-only tables are protected at the database level, not only in code.
- Hash columns store digests only; raw PII, tokens and secrets never land here.
- Tests apply every revision to a temporary PostgreSQL database, so a new
  migration must upgrade and downgrade cleanly and match the ORM models.
