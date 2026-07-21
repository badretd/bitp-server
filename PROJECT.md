# Task: Build the `bitp` FastAPI Server, Public Website, and Moderation Admin Panel

Create a production-oriented backend and web application for `bitp`.

`bitp` is a digital traveler distributed as a terminal application. A user runs the client, optionally takes a screenshot, enters a location and a short note, and submits the visit to this server.

The server must:

1. Accept visit submissions from the Rust client.
2. Store submission metadata and optional screenshots.
3. Put every submission into a moderation queue.
4. Provide a secure administration interface.
5. Allow a root administrator to invite additional administrators.
6. Support role-based permissions for administrators.
7. Provide a public homepage and public journey feed.
8. Publish only approved submissions.
9. Provide a stable API contract for the future Rust client.
10. Include tests, migrations, documentation, and a local development environment.

The result should be a functional vertical slice, not a collection of empty scaffolding files.

## 1. Required technology stack

Use:

* Python 3.12 or newer.
* FastAPI.
* SQLAlchemy 2.x with asynchronous database access.
* PostgreSQL as the primary production database.
* Alembic for database migrations.
* Pydantic v2.
* Jinja2 templates for server-rendered pages.
* HTMX for lightweight interactive administration features.
* Minimal JavaScript only where HTMX is insufficient.
* Tailwind CSS or carefully organized plain CSS.
* `python-multipart` for multipart form submissions.
* `httpx` for tests.
* `pytest`.
* `pytest-asyncio`.
* `ruff`.
* `mypy`.
* `uv` or Poetry for dependency management.
* Docker and Docker Compose for local deployment.

Use PostgreSQL in Docker for development and testing.

Do not use SQLite as the main implementation. SQLite may be used only for isolated unit tests if absolutely necessary, but PostgreSQL integration tests must exist.

For file storage, implement a storage abstraction with:

* Local filesystem storage for development.
* An interface that can later support S3-compatible storage.

Do not require S3 for the first working version.

## 2. Product model

A `bitp` client represents a digital traveler moving between computers.

Each client submission creates a visit containing:

* A client-generated unique submission ID.
* A traveler ID.
* A user-provided location.
* A user-provided note.
* An optional screenshot.
* Client version.
* Platform.
* Submission timestamp.
* Moderation status.
* Moderation history.

All new visits must begin in the `pending` state.

Only approved visits may appear on public pages or public API endpoints.

## 3. Recommended project structure

Use a modular structure similar to:

```text
bitp-server/
├── app/
│   ├── main.py
│   ├── config.py
│   ├── database.py
│   ├── dependencies.py
│   ├── lifespan.py
│   ├── logging.py
│   ├── security.py
│   ├── models/
│   │   ├── admin.py
│   │   ├── admin_invitation.py
│   │   ├── admin_session.py
│   │   ├── traveler.py
│   │   ├── visit.py
│   │   ├── moderation_event.py
│   │   └── audit_log.py
│   ├── schemas/
│   │   ├── api.py
│   │   ├── admin.py
│   │   ├── traveler.py
│   │   └── visit.py
│   ├── repositories/
│   │   ├── admins.py
│   │   ├── invitations.py
│   │   ├── travelers.py
│   │   └── visits.py
│   ├── services/
│   │   ├── authentication.py
│   │   ├── authorization.py
│   │   ├── invitations.py
│   │   ├── moderation.py
│   │   ├── submissions.py
│   │   ├── storage.py
│   │   └── image_validation.py
│   ├── api/
│   │   ├── router.py
│   │   ├── health.py
│   │   ├── submissions.py
│   │   └── public.py
│   ├── web/
│   │   ├── public.py
│   │   ├── auth.py
│   │   └── admin.py
│   ├── templates/
│   │   ├── base.html
│   │   ├── public/
│   │   │   ├── home.html
│   │   │   ├── journey.html
│   │   │   └── visit.html
│   │   ├── auth/
│   │   │   ├── root_login.html
│   │   │   ├── admin_login.html
│   │   │   └── accept_invitation.html
│   │   └── admin/
│   │       ├── base.html
│   │       ├── dashboard.html
│   │       ├── moderation_queue.html
│   │       ├── submission_detail.html
│   │       ├── admins.html
│   │       ├── invite_admin.html
│   │       └── audit_log.html
│   └── static/
│       ├── css/
│       ├── js/
│       └── images/
├── migrations/
├── tests/
│   ├── unit/
│   ├── integration/
│   └── e2e/
├── uploads/
├── scripts/
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
├── .env.example
└── README.md
```

The exact structure may differ, but preserve clear separation between:

* API transport.
* Server-rendered web pages.
* Authentication.
* Authorization.
* Business logic.
* Database access.
* File storage.
* Moderation.
* Templates.
* Tests.

Do not put the entire application in one router or one service file.

## 4. Environment configuration

Use Pydantic Settings.

Create `.env.example` containing at least:

```env
APP_ENV=development
APP_HOST=0.0.0.0
APP_PORT=8000
APP_BASE_URL=http://localhost:8000

DATABASE_URL=postgresql+asyncpg://bitp:bitp@db:5432/bitp

ROOT_ADMIN_SECRET=replace-with-a-long-random-secret
SESSION_SECRET=replace-with-another-long-random-secret
INVITATION_SIGNING_SECRET=replace-with-another-long-random-secret

LOCAL_STORAGE_PATH=./uploads
MAX_SCREENSHOT_SIZE_MB=8

SESSION_COOKIE_SECURE=false
SESSION_COOKIE_SAMESITE=lax
SESSION_TTL_HOURS=12

INVITATION_TTL_HOURS=48
```

Requirements:

* Fail fast during startup if required secrets are missing.
* Reject obviously weak secrets in production.
* Do not print secrets in logs.
* Do not include `.env` in version control.
* Generate `.env.example`, but never generate a real production secret into tracked files.
* Document secure secret generation.

## 5. Root administrator authentication

The root administrator must authenticate using the secret stored in:

```env
ROOT_ADMIN_SECRET
```

Implement a dedicated root login page:

```text
/admin/root-login
```

The page should contain one password-type input:

```text
Root secret
```

The secret must be submitted using an HTTPS-compatible POST form.

Security requirements:

* Never place the root secret in a URL.
* Never accept the root secret through query parameters.
* Never log the submitted secret.
* Never store the root secret in the database.
* Never store the root secret directly in a cookie.
* Never return it in HTML, JSON, redirects, errors, or debug pages.
* Compare secrets using a constant-time comparison function.
* Apply strict rate limiting to root-login attempts.
* Add a generic error message for failed attempts.
* Avoid revealing whether the submitted value had the correct length or format.
* Protect the login form with CSRF protection.
* In production, require HTTPS.
* Add secure response headers.
* Record successful and failed root login attempts in a security audit log without recording the submitted secret.

After successful verification, create a server-side root session.

The browser cookie should contain only a random opaque session identifier.

The session cookie must be:

* `HttpOnly`.
* `Secure` in production.
* `SameSite=Lax` or stricter.
* Rotated after authentication.
* Expiring.
* Invalidated on logout.

Do not use the raw root secret as a permanent bearer token.

The root account is a special application identity and does not need a database password.

Represent it inside authorization logic as a root principal with unrestricted administrative permissions.

## 6. Administrator accounts

The root administrator must be able to invite additional administrators.

Non-root administrators must not authenticate with the root secret.

Invited administrators should create their own account by accepting an invitation.

Recommended authentication method:

* Email or username.
* Strong password.
* Password hashing with Argon2id.
* Server-side sessions.

Do not store plaintext passwords.

Administrator model:

```text
Admin
- id: UUID
- email: string, unique
- display_name: string
- password_hash: string
- role: enum
- is_active: bool
- created_at: datetime
- updated_at: datetime
- last_login_at: datetime | null
- invited_by_admin_id: UUID | null
- created_by_root: bool
```

The root identity itself does not have to be stored as a normal administrator record.

## 7. Administrator invitations

Root administrators can invite administrators of any non-root role.

Administrators with the appropriate permission may invite only roles below their own permission level.

Invitation model:

```text
AdminInvitation
- id: UUID
- email: string
- role: enum
- token_hash: string
- invited_by_admin_id: UUID | null
- invited_by_root: bool
- expires_at: datetime
- accepted_at: datetime | null
- revoked_at: datetime | null
- created_at: datetime
```

Invitation requirements:

* Generate a cryptographically secure random invitation token.
* Store only a hash of the token.
* Show the raw token only in the invitation URL.
* Make invitations single-use.
* Set an expiration time.
* Allow revocation.
* Prevent acceptance after expiration, revocation, or prior use.
* Do not expose whether an arbitrary email already has an account.
* Add rate limits to invitation acceptance.
* Log creation, revocation, and acceptance in the audit log.

For the MVP, email delivery is not required.

After creating an invitation, show a copyable invitation link to the authorized administrator.

Structure the invitation service so email delivery can be added later.

## 8. Roles and permissions

Implement explicit role-based access control.

Required roles:

```text
ROOT
ADMIN_MANAGER
MODERATOR
VIEWER
```

### `ROOT`

Authenticated only through `ROOT_ADMIN_SECRET`.

Permissions:

* Full access.
* Invite any non-root administrator.
* Change administrator roles.
* Disable or reactivate administrators.
* Revoke invitations.
* View all audit logs.
* Moderate submissions.
* Delete submissions.
* Access system settings.
* Override moderation decisions.

No administrator may assign the `ROOT` role.

The root role must never be stored as an invitation target.

### `ADMIN_MANAGER`

Permissions:

* Invite `MODERATOR` and `VIEWER` administrators.
* Revoke invitations they are allowed to manage.
* View administrator accounts.
* Disable or reactivate `MODERATOR` and `VIEWER` accounts.
* Change roles between `MODERATOR` and `VIEWER`.
* Moderate submissions.
* View audit logs relevant to moderation and administrators below their level.

Restrictions:

* Cannot create or promote another `ADMIN_MANAGER`.
* Cannot modify root access.
* Cannot modify another `ADMIN_MANAGER`.
* Cannot delete audit logs.
* Cannot change environment-backed configuration.

### `MODERATOR`

Permissions:

* View the moderation queue.
* View submission details.
* Approve submissions.
* Reject submissions.
* Add an internal moderation note.
* View previously moderated submissions.

Restrictions:

* Cannot manage administrators.
* Cannot invite administrators.
* Cannot view sensitive security logs.
* Cannot delete approved submissions unless explicitly granted later.
* Cannot alter roles.

### `VIEWER`

Permissions:

* View the dashboard.
* View submissions and their statuses.
* View public information.
* View screenshots inside the admin interface.

Restrictions:

* Cannot approve or reject submissions.
* Cannot edit submission data.
* Cannot manage administrators.
* Cannot create invitations.

Implement permissions through a centralized authorization service or dependency.

Do not scatter role comparisons throughout route handlers.

Examples:

```python
require_permission(Permission.MODERATE_SUBMISSION)
require_permission(Permission.MANAGE_ADMINS)
```

Add automated tests for every role boundary.

## 9. Database models

### Traveler

```text
Traveler
- id: UUID
- public_slug: string, unique
- created_at: datetime
- last_seen_at: datetime | null
- visit_count: integer
```

The Rust client submits a `traveler_id`.

Create the traveler automatically if it does not exist, unless the value is invalid.

Do not use sequential public identifiers.

### Visit

```text
Visit
- id: UUID
- client_submission_id: UUID, unique
- traveler_id: UUID, foreign key
- location: string
- note: string
- screenshot_storage_key: string | null
- screenshot_original_filename: string | null
- screenshot_content_type: string | null
- screenshot_size_bytes: integer | null
- client_version: string
- platform: string
- moderation_status: enum
- public_slug: string, unique
- created_at: datetime
- updated_at: datetime
- approved_at: datetime | null
- rejected_at: datetime | null
- moderated_by_admin_id: UUID | null
- moderated_by_root: bool
- rejection_reason: string | null
```

Moderation statuses:

```text
pending
approved
rejected
```

Do not expose pending or rejected visits through public endpoints.

### Moderation event

Create an immutable moderation history.

```text
ModerationEvent
- id: UUID
- visit_id: UUID
- previous_status: enum | null
- new_status: enum
- moderator_admin_id: UUID | null
- performed_by_root: bool
- internal_note: string | null
- created_at: datetime
```

Do not overwrite moderation history when a decision changes.

### Audit log

```text
AuditLog
- id: UUID
- actor_type: root | admin | anonymous | system
- actor_admin_id: UUID | null
- action: string
- target_type: string | null
- target_id: UUID | null
- metadata: JSON
- ip_hash: string | null
- created_at: datetime
```

Never store secrets, passwords, invitation tokens, raw session IDs, or full sensitive request bodies in audit metadata.

Do not allow administrators to edit or delete audit entries.

## 10. Client submission API

Implement:

```http
POST /api/v1/submissions
Content-Type: multipart/form-data
```

Fields:

```text
client_submission_id: UUID
traveler_id: UUID
location: string
note: string
client_version: string
platform: string
screenshot: optional file
```

Validation:

* `client_submission_id` must be a valid UUID.
* `traveler_id` must be a valid UUID.
* `location` must contain 2–100 characters after trimming.
* `note` must contain 1–500 characters after trimming.
* `client_version` must contain 1–50 safe characters.
* `platform` must contain 1–50 safe characters.
* Screenshot is optional.
* Reject unexpected multipart fields if practical.
* Reject null bytes and unsafe control characters.
* Normalize line endings.
* Do not trust the uploaded filename.

Successful response:

```json
{
  "id": "019c0000-0000-7000-8000-000000000001",
  "client_submission_id": "019c0000-0000-7000-8000-000000000002",
  "traveler_id": "019c0000-0000-7000-8000-000000000003",
  "status": "pending",
  "message": "Submission received and queued for moderation"
}
```

Return HTTP `201 Created` for a newly created submission.

## 11. Idempotency

`client_submission_id` must provide idempotency.

If a request with the same `client_submission_id` is repeated:

* Do not create a duplicate visit.
* Do not duplicate the screenshot.
* Return the existing submission.
* Return a stable response.
* Do not allow the repeated request to mutate the original content.

If the same ID is reused with different content, return HTTP `409 Conflict`.

Implement tests for:

* Identical retry.
* Conflicting retry.
* Concurrent duplicate requests.

## 12. Screenshot validation and storage

The server must treat uploaded files as untrusted.

For the MVP, accept only:

* PNG.
* JPEG.
* WebP, only if safely supported by the chosen image library.

Requirements:

* Enforce maximum body and file size.
* Do not trust the declared MIME type.
* Verify the image by decoding it.
* Reject malformed files.
* Reject files with unsupported dimensions.
* Set a maximum pixel count to protect against decompression bombs.
* Generate a random storage filename.
* Do not preserve user-controlled directory paths.
* Strip metadata by decoding and re-encoding the image.
* Store only the sanitized version.
* Do not make raw upload directories publicly browsable.
* Serve public images through controlled routes or generated storage URLs.
* Set safe response headers.
* Prevent uploaded content from executing as HTML, SVG, JavaScript, or another active format.

Recommended development storage layout:

```text
uploads/
└── visits/
    └── <traveler-id>/
        └── <visit-id>/
            └── screenshot.webp
```

Use atomic writes.

Delete a stored file if the database transaction fails.

Avoid orphaned files where practical.

## 13. Additional API endpoints

Implement:

```http
GET /api/v1/health
GET /api/v1/public/stats
GET /api/v1/public/visits
GET /api/v1/public/visits/{public_slug}
GET /api/v1/public/travelers/{public_slug}
```

### Health

```json
{
  "status": "ok"
}
```

A deeper health endpoint may additionally check PostgreSQL and storage access, but must not expose secrets.

### Public statistics

Return:

* Approved visit count.
* Known traveler count.
* Distinct approved locations if reasonably derivable.
* Latest approved visit timestamp.

Only count approved visits in public statistics.

### Public visit list

Support:

* Pagination.
* Stable ordering.
* Filtering by traveler.
* Reasonable maximum page size.

Do not expose:

* Internal database IDs where public slugs suffice.
* Moderation notes.
* Rejection reasons.
* Administrator identities.
* Storage filesystem paths.
* Raw audit data.
* Pending or rejected visits.

## 14. Public homepage

Create a polished server-rendered homepage at:

```text
/
```

The design should match the `bitp` concept:

* Dark terminal-inspired visual language.
* Monospace typography.
* Friendly rather than aggressive hacker aesthetics.
* Lots of empty space.
* Subtle terminal animation.
* Responsive layout.
* Accessible contrast.
* Works without JavaScript for core content.

Suggested hero copy:

```text
bitp

a digital passenger
that cannot travel without people
```

Suggested calls to action:

```text
Download bitp
View the journey
```

The download button may point to a configurable placeholder URL until the Rust client release exists.

Use an environment variable:

```env
BITP_DOWNLOAD_URL=
```

If it is empty, display:

```text
Client coming soon
```

Homepage sections:

1. Hero with the `bitp` face.
2. Short explanation of the experiment.
3. Public statistics.
4. Latest approved visit.
5. Recent approved visits.
6. “How it works” section.
7. Privacy and consent explanation.
8. Download section.
9. Link to the full journey.
10. Footer with project information.

The face on the website should reference the terminal mascot design.

It may be drawn with HTML and CSS using `#` characters, but it must remain lightweight.

Do not use a large frontend framework.

## 15. Public journey page

Create:

```text
/journey
```

Display approved visits as a chronological feed.

Each visit card should include:

* Sanitized screenshot if present.
* Location.
* Note.
* Public timestamp.
* Traveler public identifier or friendly short ID.
* Link to the individual visit page.

Requirements:

* Pagination or “load more”.
* Graceful layout when no screenshot exists.
* Responsive images.
* Lazy loading.
* Safe HTML escaping.
* No rendering of user-provided Markdown or raw HTML.
* Notes should be displayed as plain text.

Create:

```text
/journey/{public_slug}
```

Display one approved visit.

Return `404` for pending, rejected, or unknown visits.

## 16. Admin interface

Create a server-rendered administration interface under:

```text
/admin
```

The admin UI should be practical and clean.

Use:

* Jinja2.
* HTMX.
* Minimal JavaScript.
* Accessible forms.
* Keyboard-friendly controls.
* Clear status colors and labels.
* Responsive layouts.

Do not expose the admin interface through the public API.

### Admin dashboard

Create:

```text
/admin
```

Show:

* Pending submissions count.
* Approved submissions count.
* Rejected submissions count.
* Visits submitted today.
* Recent moderation activity.
* Active administrator count.
* Outstanding invitation count.
* Storage usage if practical.
* Recent failed login attempts visible only to root or authorized managers.

### Moderation queue

Create:

```text
/admin/moderation
```

Features:

* List pending submissions.
* Pagination.
* Screenshot thumbnail.
* Location.
* Note preview.
* Client version.
* Platform.
* Submission time.
* Traveler identifier.
* Open-detail action.
* Approve action.
* Reject action.

Support filters:

* Status.
* Date range.
* Has screenshot.
* Platform.
* Traveler ID.
* Location text search.

Provide a sensible default ordering, such as oldest pending first.

### Submission detail

Create:

```text
/admin/submissions/{id}
```

Show:

* Full sanitized screenshot.
* Location.
* Note.
* Client version.
* Platform.
* Traveler information.
* Submission time.
* Current moderation status.
* Complete moderation history.
* Internal moderation-note field.
* Approve button.
* Reject button.
* Rejection reason field.
* Optional root-only delete action.

Moderation actions should work with HTMX where possible.

Require CSRF protection.

After an action:

* Update the status without a full-page reload where practical.
* Display a success message.
* Add an immutable moderation event.
* Add an audit log entry.
* Prevent accidental duplicate decisions caused by repeated clicks.
* Use database transactions.

A moderator must be able to change a previous decision if authorized, but every transition must remain in the history.

### Administrator management

Create:

```text
/admin/admins
```

Visible to root and authorized administrator managers.

Show:

* Email.
* Display name.
* Role.
* Active status.
* Created time.
* Last login.
* Invited by.
* Actions permitted for the current actor.

Supported actions:

* Invite administrator.
* Change role within allowed boundaries.
* Disable account.
* Reactivate account.
* Revoke active sessions.
* View non-sensitive audit history for the administrator.

Root-only actions:

* Promote or demote `ADMIN_MANAGER`.
* Manage any non-root administrator.
* Revoke all sessions for any administrator.

Never allow:

* Assigning `ROOT`.
* An administrator changing their own role.
* An administrator disabling themselves through the normal interface.
* A lower role modifying a higher or equal role.
* Removing the final usable management path without a warning and explicit root confirmation.

### Invitation interface

Create:

```text
/admin/invitations/new
```

Form fields:

* Email.
* Display name, optional.
* Role.
* Expiration duration.

After creation:

* Show the invitation URL once.
* Provide a copy button.
* Warn that the raw invitation token will not be displayed again.
* Allow later revocation.
* Do not store the raw token.

Create an invitation acceptance page:

```text
/admin/invitations/{token}
```

The invited user sets:

* Display name.
* Password.
* Password confirmation.

After successful acceptance:

* Mark the invitation as used.
* Create the administrator account.
* Create a session.
* Redirect to the dashboard.
* Add audit events.

## 17. Regular administrator login

Create:

```text
/admin/login
```

Fields:

* Email.
* Password.

Requirements:

* Generic failure messages.
* Rate limiting.
* Password verification using Argon2id.
* Session rotation after login.
* Login audit events.
* Secure logout.
* Optional “log out all sessions” action.
* Disabled users cannot authenticate.
* Existing sessions for disabled users should stop working.

Do not use JWT in browser local storage.

Prefer opaque server-side sessions.

## 18. Session model

Use server-side sessions stored in PostgreSQL or a dedicated session repository.

Suggested model:

```text
AdminSession
- id: UUID
- token_hash: string, unique
- admin_id: UUID | null
- is_root: bool
- created_at: datetime
- expires_at: datetime
- last_seen_at: datetime
- revoked_at: datetime | null
- user_agent_hash: string | null
- ip_hash: string | null
```

Requirements:

* Store only a hash of the session token.
* Rotate session tokens after authentication.
* Revoke on logout.
* Check active status on every protected request.
* Expire inactive or old sessions.
* Allow root to revoke administrator sessions.
* Do not display raw session IDs.

## 19. Security requirements

Implement and document:

* CSRF protection for all state-changing web forms.
* Strict input validation.
* Output escaping.
* Secure cookies.
* Production HTTPS assumptions.
* Content Security Policy.
* `X-Content-Type-Options: nosniff`.
* Referrer Policy.
* Frame-ancestor restrictions.
* Rate limiting for login, root login, invitation acceptance, and submission endpoints.
* Request size limits.
* Safe error pages.
* No stack traces in production.
* Structured logs.
* Secret redaction.
* Password hashing with Argon2id.
* Constant-time root-secret comparison.
* Server-side sessions.
* Image sanitization.
* Database transactions for moderation and invitations.
* Protection against mass assignment.
* Protection against insecure direct object references.
* Permission checks at the service level as well as route level where practical.

Do not implement security theater.

Every security-related mechanism should have a clear purpose and automated tests where feasible.

## 20. Root-secret operational rules

Document the consequences of using an environment-backed root secret.

Include these rules in the README:

* The root secret must be long and randomly generated.
* The root secret must be stored in a deployment secret manager when possible.
* It must never be committed.
* Rotating `ROOT_ADMIN_SECRET` invalidates future root logins using the old value.
* Existing root sessions may optionally be revoked on application restart or explicit rotation.
* Root login should be used only for administrative bootstrap and emergency management.
* Day-to-day moderation should be performed through invited administrator accounts.
* Production deployments should restrict `/admin/root-login` by network policy where possible.

Implement an optional setting:

```env
ROOT_LOGIN_ENABLED=true
```

When disabled:

* Existing authorized root sessions may be handled according to documented policy.
* New root-secret logins must be rejected.
* Regular administrator login must continue to work.

## 21. Moderation workflow

All incoming submissions begin as:

```text
pending
```

Allowed transitions:

```text
pending -> approved
pending -> rejected
approved -> rejected
rejected -> approved
```

Every transition must:

* Check authorization.
* Lock or safely update the record.
* Create a moderation event.
* Create an audit log entry.
* Set the appropriate timestamps.
* Avoid duplicate history events for accidental repeated identical requests.

Require a rejection reason when changing to `rejected`.

An internal note may be optional for approval.

Public visibility must be based strictly on current `approved` status.

## 22. Deletion policy

Do not hard-delete submissions by default.

Implement a root-only removal workflow.

Preferred model:

* Add `deleted_at`.
* Add `deleted_by_root`.
* Remove the visit from all public queries.
* Preserve audit history.
* Delete or quarantine the screenshot according to a documented retention policy.

If implementing soft deletion would significantly delay the MVP, provide a root-only hard-delete action with:

* Explicit confirmation.
* Audit logging before deletion.
* Safe file cleanup.
* Tests.

Soft deletion is preferred.

## 23. Main API error format

Use a consistent JSON error structure:

```json
{
  "error": {
    "code": "INVALID_SCREENSHOT",
    "message": "The uploaded screenshot could not be processed",
    "details": {}
  }
}
```

Do not expose internal exception messages.

Include stable error codes for the Rust client.

At minimum:

```text
VALIDATION_ERROR
INVALID_SCREENSHOT
SCREENSHOT_TOO_LARGE
UNSUPPORTED_SCREENSHOT_TYPE
DUPLICATE_SUBMISSION_CONFLICT
RATE_LIMITED
STORAGE_ERROR
INTERNAL_ERROR
```

## 24. OpenAPI contract

Generate accurate OpenAPI documentation for public client API endpoints.

Requirements:

* Clear descriptions.
* Multipart field documentation.
* Example requests and responses.
* Error examples.
* Correct status codes.
* Public API tags.
* Do not expose administration-only HTML routes as client API documentation unless useful.
* Export the generated OpenAPI schema to:

```text
docs/openapi.json
```

Add a command or script to regenerate it.

The Rust client will use this contract.

## 25. Tests

Add meaningful automated tests.

### Authentication tests

* Correct root secret creates a root session.
* Incorrect root secret fails.
* Root secret never appears in responses.
* Root login rate limiting works.
* Disabled root login rejects new root authentication.
* Administrator password login works.
* Disabled administrators cannot log in.
* Logout revokes the session.
* Revoked sessions cannot access protected pages.

### Invitation tests

* Root can invite every non-root role.
* `ADMIN_MANAGER` can invite `MODERATOR`.
* `ADMIN_MANAGER` can invite `VIEWER`.
* `ADMIN_MANAGER` cannot invite `ADMIN_MANAGER`.
* `MODERATOR` cannot invite anyone.
* Invitation tokens are single-use.
* Expired invitations fail.
* Revoked invitations fail.
* Raw invitation tokens are not stored.
* Invitation acceptance creates an administrator.

### Authorization tests

* Viewer cannot moderate.
* Moderator can moderate.
* Moderator cannot manage administrators.
* Admin manager cannot modify another admin manager.
* Root can manage all non-root administrators.
* Nobody can assign the root role.
* Lower roles cannot modify higher roles.

### Submission tests

* Valid text-only submission succeeds.
* Valid screenshot submission succeeds.
* Invalid image is rejected.
* Oversized image is rejected.
* Unsupported format is rejected.
* Sanitized image is stored.
* Identical idempotent retry returns the existing visit.
* Conflicting retry returns `409`.
* Every new submission is pending.
* Pending and rejected visits are not public.
* Approved visits become public.

### Moderation tests

* Approving creates a moderation event.
* Rejecting requires a reason.
* Changing a decision preserves history.
* Unauthorized roles cannot change status.
* Repeated identical moderation actions do not create accidental duplicates.

### Web tests

* Homepage renders.
* Journey page displays only approved visits.
* Pending visit page returns `404`.
* Admin routes redirect anonymous users to login.
* CSRF protection rejects invalid requests.
* Administrator-management controls respect role permissions.

## 26. Development fixtures

Provide a development seed command.

It may create:

* Several travelers.
* Pending submissions.
* Approved submissions.
* Rejected submissions.
* Screenshots using generated placeholder images.
* One invited moderator account only when explicitly requested through a development command.

Do not seed known production credentials automatically.

Provide a command such as:

```bash
python -m app.scripts.seed_demo
```

## 27. Docker development environment

Create:

```text
docker-compose.yml
```

Services:

* `app`
* `db`

Optional:

* `mailpit` only if invitation email delivery is later added.

The development workflow should support:

```bash
docker compose up --build
```

Run migrations using a documented command.

Add health checks.

Use volumes for:

* PostgreSQL data.
* Local uploaded screenshots.

Do not run the application as root inside the production container.

## 28. README requirements

Write a detailed README containing:

* Project purpose.
* Architecture overview.
* Local setup.
* Environment variables.
* Secret generation.
* Database migrations.
* Running tests.
* Running linters.
* Starting Docker Compose.
* Root login behavior.
* Administrator invitation flow.
* Role matrix.
* Submission API contract.
* Screenshot security rules.
* Storage behavior.
* OpenAPI export.
* Deployment notes.
* Backup considerations.
* Current MVP limitations.

Include example commands for:

```bash
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy app
```

## 29. User-interface style

Use a consistent design language across the public site and admin area.

### Public site

* Terminal-inspired.
* Dark background.
* Monospace accents.
* Friendly character.
* Large `bitp` face.
* Minimal visual noise.
* Subtle animations.
* Strong storytelling.

### Admin interface

* Practical rather than theatrical.
* Dense enough for moderation work.
* Clear information hierarchy.
* Easy-to-read screenshots.
* Obvious status labels.
* Accessible buttons.
* Destructive actions clearly differentiated.
* Works well on desktop and remains usable on mobile.

Do not make the admin panel look like a decorative landing page.

## 30. Implementation stages

Implement the project in this order.

### Phase 1: foundation

* Project setup.
* Configuration.
* PostgreSQL.
* SQLAlchemy.
* Alembic.
* Application factory or clean startup.
* Health endpoint.
* Base templates.
* Docker environment.

### Phase 2: submission API

* Traveler model.
* Visit model.
* Multipart endpoint.
* Idempotency.
* Image validation.
* Local storage.
* API tests.
* OpenAPI examples.

### Phase 3: public website

* Homepage.
* Public statistics.
* Journey feed.
* Individual approved visit page.
* Responsive styling.

### Phase 4: root authentication

* Root login form.
* Constant-time secret verification.
* Server-side root session.
* Rate limiting.
* CSRF.
* Logout.
* Audit logging.

### Phase 5: administrator accounts

* Administrator model.
* Password hashing.
* Login.
* Session management.
* Invitations.
* Invitation acceptance.
* Roles and permissions.

### Phase 6: moderation interface

* Dashboard.
* Queue.
* Submission detail.
* Approve and reject actions.
* Moderation history.
* HTMX interactions.

### Phase 7: administrator management

* Administrator list.
* Invitation management.
* Role changes.
* Disable and reactivate.
* Session revocation.
* Permission tests.

### Phase 8: hardening

* Security headers.
* Rate limits.
* Error handling.
* Logging redaction.
* Full tests.
* Documentation.
* Production container improvements.

Do not build all HTML first and leave the backend unfinished.

Complete one working vertical slice at a time.

## 31. Quality gates

After each phase, run:

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy app
uv run pytest
```

Also run migrations against a fresh PostgreSQL database.

Do not claim the project is finished while any quality gate fails.

## 32. Definition of done

The project is complete when:

* Docker Compose starts the application and PostgreSQL.
* Migrations create the database successfully.
* The Rust-client submission endpoint accepts text and optional screenshots.
* Duplicate submissions are handled idempotently.
* Every new visit enters the pending queue.
* Approved visits appear on the public site.
* Pending and rejected visits stay private.
* The homepage is complete and responsive.
* The journey feed is functional.
* Root can authenticate using the `.env` secret.
* The root secret is never stored or exposed.
* Root can invite administrators.
* Invitation tokens expire and are single-use.
* Administrators can create passwords and log in.
* Roles and permission boundaries work.
* Moderators can approve and reject submissions.
* Viewers cannot modify data.
* Admin managers can manage only lower-level roles.
* Root can manage all non-root administrators.
* The administration interface is usable.
* Audit and moderation histories are preserved.
* Screenshots are validated and sanitized.
* Tests pass.
* Ruff passes.
* Mypy passes.
* The OpenAPI contract is exported.
* The README fully explains local setup and security behavior.

Before coding, produce a concise implementation plan and identify major security-sensitive areas.

Then implement the project incrementally.

Do not replace required functionality with placeholders unless the missing external service is explicitly outside the MVP, such as email delivery or S3 storage.
