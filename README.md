# bitp server

This repository contains the first three phases of the `bitp` digital traveler's FastAPI server:
the application foundation, idempotent client submission API, and public journey website.

## Architecture

- `app/api`: versioned JSON API routes. `/api/v1/health` is a shallow liveness check and
  `/api/v1/health/ready` verifies PostgreSQL without returning connection details.
- `app/web` and `app/templates`: responsive, server-rendered public journey pages.
- `app/config.py`: environment-only configuration validated by Pydantic Settings.
- `app/database.py`: SQLAlchemy async engine, declarative metadata, and session factory.
- `app/models.py`: traveler and visit persistence models.
- `app/services/screenshots.py`: bounded image validation, metadata stripping, and atomic storage.
- `app/services/public_journey.py`: the approved-only query boundary shared by HTML and JSON.
- `migrations`: Alembic's async migration environment and the Phase 1 baseline revision.

Moderation and authentication belong to later phases.

## Public journey

The terminal-inspired homepage at `/` summarizes the experiment, displays public statistics and
recent approved visits, and uses `BITP_DOWNLOAD_URL` when a client build is available. `/journey`
is a stable, paginated feed and `/journey/{public_slug}` is an individual visit log. Pending and
rejected records return `404`; screenshot files are available only through approved visit routes
with a fixed WebP content type and `nosniff` protection.

Read-only JSON equivalents are available at:

- `GET /api/v1/public/stats`
- `GET /api/v1/public/visits` (`page`, `page_size`, and optional `traveler` query parameters)
- `GET /api/v1/public/visits/{public_slug}`
- `GET /api/v1/public/travelers/{public_slug}`

These responses expose public slugs and journey content only. They never include internal IDs,
storage keys, rejection information, or moderator data.

## Client submissions

Rust clients submit `multipart/form-data` to `POST /api/v1/submissions`. The client-generated
`client_submission_id` is an idempotency key: an identical retry returns the original visit,
while reuse with different content returns `409`. Screenshots are decoded and re-encoded as WebP
under `LOCAL_STORAGE_PATH`; declared MIME types and filename paths are never trusted.

Regenerate the checked-in API contract after changing public endpoints:

```bash
uv run python scripts/export_openapi.py
```

## Local setup

Prerequisites are Python 3.12+, `uv`, Docker, and Docker Compose.

```bash
cp .env.example .env
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
```

For Docker development, first copy `.env.example` to `.env`, replace the development secrets,
then run:

```bash
docker compose up --build
docker compose exec app alembic upgrade head
```

The app is available at <http://localhost:8000>. PostgreSQL is kept on a named volume and is
not published to the host. Uploaded files use a separate named volume.

## Configuration and secrets

All supported settings and safe examples are documented in `.env.example`. `DATABASE_URL` must
use the `postgresql+asyncpg` driver. Startup fails if a required value is absent. Production also
requires HTTPS, secure session cookies, and three non-placeholder secrets of at least 32
characters. Pydantic's `SecretStr` prevents accidental plaintext rendering.

Generate separate secrets (do not reuse them) with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Never commit `.env`. Store production secrets in the deployment platform's secret manager.

## Database and migrations

```bash
uv run alembic revision --autogenerate -m "describe change"
uv run alembic upgrade head
uv run alembic downgrade -1
```

PostgreSQL is the only supported application database. A memory-only SQLite database is used by
one isolated unit test for the generic SQLAlchemy session factory; application settings reject a
SQLite URL. The PostgreSQL integration check can be run against a dedicated test database:

```bash
RUN_POSTGRES_TESTS=1 DATABASE_URL=postgresql+asyncpg://bitp:bitp@localhost:5432/bitp_test uv run pytest tests/integration/test_postgres_readiness.py
```

Do not point tests at a database containing data you care about.

## Quality gates

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy app
```

## Deployment notes

The final image runs as the unprivileged `bitp` user. Terminate TLS at a trusted reverse proxy,
back up PostgreSQL and uploaded files, and run migrations as an explicit release step. Compose
credentials are development-only.

Current MVP limitations are intentional: moderation, authentication, broad application security
headers, and production object storage arrive in subsequent phases. Until moderation exists,
approved records must be prepared directly in development data to appear publicly.
