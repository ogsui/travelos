# Installing and using TravelOS as a package (task 041 / OSS distribution)

Current version: **0.0.1 "Blueprint"** (`__version__` / `__version_name__`, also exposed in `GET /health` and `travelos --version`).

TravelOS is a typed, MIT-licensed Python 3.12 package with bundled prompts, schemas, synthetic
fixtures, example configuration and Alembic migrations. It can be installed from a wheel or
published to PyPI and used as a library or through the `travelos` CLI.

## Container image (GitHub Packages)
Each release publishes `ghcr.io/ogsui/travelos:<tag>` (and `:latest`) to GitHub Packages:
```sh
echo "<PAT with read:packages>" | docker login ghcr.io -u <user> --password-stdin
docker pull ghcr.io/ogsui/travelos:v0.0.1
```
For local builds: `docker build -t travelos:local .`.

## Build and install
```sh
python -m pip wheel . --no-deps -w dist
python -m venv .venv
.venv\Scripts\python -m pip install dist/travelos-*.whl   # Linux/macOS: .venv/bin/pip ...
travelos --version
```
Optional extras: `pip install "travelos[pdf]"` (WeasyPrint) and `pip install "travelos[dev]"`
(tests, lint, typecheck). Runtime requires Python 3.12+, PostgreSQL 16 and Redis for the full
service; `MODE=test` + synthetic fixtures work without external accounts.

## CLI
`travelos --help` lists all commands. Common ones:

| Command | Description |
|---|---|
| `travelos serve [--host ...] [--port ...]` | Run the FastAPI app with uvicorn (uses `MODE` from env) |
| `travelos seed` | Generate deterministic synthetic fixtures and seed autonomy policies |
| `travelos create-user --email ... --role ...` | Create a local login (test mode only) |
| `travelos eval` | Print the synthetic eval gate table (`--reliability-report`, `--replay-report` measure Reliability/Speed) |
| `travelos reliability-check [--check]` | Run or verify the synthetic failure-injection baseline |
| `travelos routes` | List every documented OpenAPI route |
| `travelos status` | Print mode, environment and enabled kill switches (no secrets) |
| `travelos api-reference [--check]` | Generate or verify `docs/API_REFERENCE.md` from OpenAPI |
| `travelos sbom [--output ...]` | Generate a CycloneDX 1.5 SBOM from installed metadata and npm lockfiles |
| `travelos db-check [--database-url ...]` | Verify migration roundtrip and encryption at rest (embedded PostgreSQL with dev extras) |
| `travelos security-scan` | Scan tracked files for secrets/PII (never reads `.env`) |
| `travelos replay`, `travelos shadow-compare`, `travelos red-team`, ... | Delegate to the matching module CLI (pass `--help` through) |

`travelos --version` prints the installed version. All commands default to `MODE=test` and
synthetic data; `MODE=live` still refuses to start without `LIVE_CONFIRMED=yes`, required settings
and a complete recorded go-live checklist (`docs/PILOT_GO_LIVE.md`).

## Python API
```python
from travelos import Mode, Settings, create_app, resource_path

settings = Settings(_env_file=None, mode=Mode.TEST)
app = create_app(settings)
print(resource_path("prompts/inquiry_parser.md"))
```
`travelos` is PEP 561 typed (`py.typed`). Public exports: `__version__`, `Mode`, `Settings`,
`get_settings`, `reset_settings_cache`, `create_app`, `TravelOSClient`, `TravelOSClientError`,
`resource_path`, `resource_dir`, `resolve_resource_path`.

The typed `TravelOSClient` wraps `httpx` for server-to-server use; its methods mirror the real
OpenAPI routes (documented in `docs/API_REFERENCE.md`):
```python
from travelos import TravelOSClient

with TravelOSClient("https://api.example.test") as client:
    client.login("owner@example.test", "synthetic-password-42", totp_code="123456")
    print(client.health())
    print(client.list_approvals(status="pending"))
```
Pass `token="..."` instead of calling `login` for a service account, or inject an
`httpx.BaseTransport` for offline tests. `TravelOSClientError` carries `status_code` and `code`
without echoing credentials.

## Resource resolution and owner overrides
`resource_path(relative)` checks, in order:
1. an existing file/directory relative to the current working directory (owner override),
2. `<prefix>/share/travelos/...` from the installed wheel,
3. the source checkout root (editable install / Git clone).

Absolute paths and `..` traversal are rejected by `resource_path`; callers needing an explicit
absolute override use `resolve_resource_path`. Override bundled defaults by placing files in your
working directory — e.g. `config/business_rules.yaml`, `prompts/`, `data/` — or by setting
`PROMPTS_DIR`, `DATA_DIR` and `DATABASE_URL` in `.env`. Placeholder `config/business_rules.yaml`
reports `NEEDS_CONFIG` until the owner fills in and signs real pricing/tax rules; no values are
invented by the package.

## Database migrations from an installed wheel
The wheel includes `share/travelos/migrations` (`env.py` + `versions/`). Point Alembic at it:
```sh
alembic -c <path-to-alembic.ini> upgrade head
# or in Python:
from alembic import command
from alembic.config import Config
from travelos import resource_path
cfg = Config()
cfg.set_main_option("script_location", str(resource_path("migrations")))
cfg.set_main_option("sqlalchemy.url", "postgresql+psycopg://...")
command.upgrade(cfg, "head")
```
Docker deployments can also use the repository's `docker-compose.yml` (migrate service + API +
dashboard + public site). The Chromium PDF engine in `travelos replay` requires the source
checkout's `web/dashboard/tools/html_to_pdf.mjs`; `weasyprint` works from the wheel when its
native libraries are installed.

## Publishing (owner-gated)
CI builds and smoke-tests the wheel on every push, generates a CycloneDX 1.5 SBOM artifact
(`travelos sbom`, stdlib only — undeclared licences are recorded as `NOASSERTION` and copyleft
licences are flagged for owner review), and attaches the wheel, sdist, SBOM and `SHA256SUMS` to
tagged GitHub Releases. Publishing to PyPI (tag, token, release notes) is intentionally **not**
automated: the owner must confirm release versioning, supported Python versions, PyPI project
ownership and trust publishing before any upload.
