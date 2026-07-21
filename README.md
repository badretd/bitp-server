# bitp server

This repository contains the complete MVP of the `bitp` digital traveler's FastAPI server: an
idempotent client submission API, moderated public journey, secure administrator interface,
role-based account management, and a production-oriented hardening layer.

## Architecture

- `app/api`: versioned JSON API routes. `/api/v1/health` is a shallow liveness check and
  `/api/v1/health/ready` verifies PostgreSQL without returning connection details.
- `app/web` and `app/templates`: responsive public pages and the HTMX administration interface.
- `app/config.py`: environment-only configuration validated by Pydantic Settings.
- `app/database.py`: SQLAlchemy async engine, declarative metadata, and session factory.
- `app/models.py`: traveler, visit, administrator, invitation, session, and audit models.
- `app/services/screenshots.py`: bounded image validation, metadata stripping, and atomic storage.
- `app/services/public_journey.py`: the approved-only query boundary shared by HTML and JSON.
- `app/services/authentication.py`, `authorization.py`, and `invitations.py`: centralized identity,
  permission, password, session, and invitation boundaries.
- `app/hardening.py`: request-size and submission-rate enforcement, response headers, and
  structured log redaction.
- `migrations`: Alembic's async migration environment and incremental schema revisions.

Moderation decisions, administrator changes, invitations, session revocation, and authentication
events are recorded in immutable audit or moderation history.

## Root authentication

`/admin/root-login` accepts the environment-backed root secret through a CSRF-protected POST form.
Successful authentication creates an expiring, opaque server-side session; only its random token
is placed in an `HttpOnly`, `SameSite` cookie (`Secure` in production). Only a keyed hash is stored
in PostgreSQL. Logout revokes the record, and protected pages validate revocation and expiry on
every request. Login failures are throttled per hashed peer address and all login/logout outcomes
are appended to the audit log without credentials, raw addresses, or session tokens.

The root secret must be long and randomly generated, stored in a deployment secret manager when
possible, and never committed. Rotating it rejects future logins with the old value; existing
database sessions remain active until expiry, logout, or explicit revocation. Set
`ROOT_LOGIN_ENABLED=false` to reject all new root logins without invalidating existing sessions.
Root login is intended only for bootstrap and emergencies. Use invited administrator accounts for
day-to-day moderation, and restrict `/admin/root-login` with production
network policy where possible.

## Moderation and administrator management

Authenticated users enter at `/admin`. Viewers can inspect submissions, moderators can approve or
reject them, and administrator managers can manage moderator/viewer accounts and invitations.
Root can manage every non-root administrator. Centralized permissions protect both routes and
sensitive service operations. Every moderation transition is transactional and preserves history;
rejection requires a reason.

The administrator list supports role changes, disable/reactivate, and session revocation within
the actor's role boundary. Administrators cannot change their own role or disable themselves, and
no database row or invitation can receive the environment-only `ROOT` identity.

## Administrator accounts and invitations

Root may create invitations at `/admin/invitations/new` for any non-root role. An
`ADMIN_MANAGER` may invite only `MODERATOR` and `VIEWER` accounts. Invitation URLs are displayed
once; PostgreSQL stores only an HMAC of the random token. Acceptance is CSRF protected, expires,
is single-use, and creates an Argon2id password hash plus a fresh opaque server-side session in
one transaction. Administrators subsequently authenticate at `/admin/login`. Disabled accounts
cannot log in and their existing sessions fail validation immediately.

Permissions are centralized rather than inferred in route handlers: viewers have read-only admin
access, moderators additionally receive moderation permission, managers receive lower-role
administration permissions, and the environment-backed root principal is unrestricted. No model
or invitation can represent the `ROOT` role.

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
The complete multipart request and decoded screenshot are independently bounded. Submissions are
throttled per direct peer address and return stable JSON error codes such as `RATE_LIMITED`,
`REQUEST_TOO_LARGE`, and `INTERNAL_ERROR`.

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

Request hardening is configured with `MAX_REQUEST_SIZE_MB`, `SUBMISSION_RATE_LIMIT`, and
`RATE_LIMIT_WINDOW_SECONDS`. Application throttling is defense in depth and process-local;
multi-instance deployments must also limit at the trusted ingress or use a shared limiter. The
application hashes the direct peer address and deliberately does not trust spoofable forwarding
headers. Configure the reverse proxy as the sole direct peer and enforce end-client limits there.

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

The final image runs as the unprivileged `bitp` user. Compose makes its root filesystem read-only,
drops Linux capabilities, prevents privilege escalation, and provides writable mounts only for
uploads and bounded temporary data. Terminate TLS at a trusted reverse proxy. Production responses
include HSTS; startup rejects HTTP base URLs, insecure session cookies, and weak secrets.

Run migrations as an explicit release step before shifting traffic. Back up PostgreSQL and the
uploads volume as one encrypted recovery set and test restoration regularly. Restoring the
database without matching upload data leaves broken screenshot references. Compose credentials
are development-only.

Current MVP limitations: storage is local rather than S3-compatible, invitation email delivery is
manual, rate limiting is process-local, root-session revocation after secret rotation is explicit,
and screenshot deletion retention requires an operator policy.
