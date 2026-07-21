from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.models import ActorType, Admin, AdminRole, AdminSession, AuditLog

SESSION_COOKIE = "bitp_admin_session"
CSRF_COOKIE = "bitp_csrf"
ROOT_LOGIN_LIMIT = 5
ROOT_LOGIN_WINDOW = timedelta(minutes=15)


@dataclass(frozen=True)
class Principal:
    is_root: bool
    session_id: uuid.UUID
    admin_id: uuid.UUID | None = None
    role: AdminRole | None = None
    display_name: str = "root"


password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)
dummy_password_hash = password_hasher.hash("bitp-dummy-password-for-timing-only")


def _secret(settings: Settings) -> bytes:
    return settings.SESSION_SECRET.get_secret_value().encode()


def keyed_hash(value: str, settings: Settings) -> str:
    return hmac.new(_secret(settings), value.encode(), hashlib.sha256).hexdigest()


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password_hash: str, supplied: str) -> bool:
    try:
        return password_hasher.verify(password_hash, supplied)
    except (VerificationError, InvalidHashError):
        return False


def request_ip_hash(request: Request, settings: Settings) -> str:
    # Only trust the direct peer; forwarded headers require an explicitly trusted proxy.
    return keyed_hash(request.client.host if request.client else "unknown", settings)


def request_user_agent_hash(request: Request, settings: Settings) -> str | None:
    value = request.headers.get("user-agent")
    return keyed_hash(value, settings) if value else None


def create_csrf_token(settings: Settings) -> str:
    nonce = secrets.token_urlsafe(32)
    signature = hmac.new(_secret(settings), nonce.encode(), hashlib.sha256).hexdigest()
    return f"{nonce}.{signature}"


def valid_csrf_token(cookie_token: str | None, form_token: str | None, settings: Settings) -> bool:
    if not cookie_token or not form_token or not hmac.compare_digest(cookie_token, form_token):
        return False
    try:
        nonce, supplied = cookie_token.rsplit(".", 1)
    except ValueError:
        return False
    expected = hmac.new(_secret(settings), nonce.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, supplied)


def root_secret_matches(supplied: str, settings: Settings) -> bool:
    supplied_digest = hashlib.sha256(supplied.encode()).digest()
    expected_digest = hashlib.sha256(
        settings.ROOT_ADMIN_SECRET.get_secret_value().encode()
    ).digest()
    return hmac.compare_digest(supplied_digest, expected_digest)


async def root_login_is_limited(session: AsyncSession, ip_hash: str) -> bool:
    cutoff = datetime.now(timezone.utc) - ROOT_LOGIN_WINDOW  # noqa: UP017 -- Python 3.10 tests
    attempts = await session.scalar(
        select(func.count(AuditLog.id)).where(
            AuditLog.action == "root.login.failed",
            AuditLog.ip_hash == ip_hash,
            AuditLog.created_at >= cutoff,
        )
    )
    return (attempts or 0) >= ROOT_LOGIN_LIMIT


async def record_audit(
    session: AsyncSession,
    *,
    actor_type: ActorType,
    action: str,
    ip_hash: str | None,
    metadata: dict[str, object] | None = None,
    actor_admin_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
) -> None:
    session.add(
        AuditLog(
            actor_type=actor_type,
            action=action,
            actor_admin_id=actor_admin_id,
            target_type=target_type,
            target_id=target_id,
            ip_hash=ip_hash,
            audit_metadata=metadata or {},
        )
    )


async def create_root_session(session: AsyncSession, request: Request, settings: Settings) -> str:
    return await create_session(session, request, settings, is_root=True)


async def create_session(
    session: AsyncSession,
    request: Request,
    settings: Settings,
    *,
    is_root: bool = False,
    admin_id: uuid.UUID | None = None,
) -> str:
    token = secrets.token_urlsafe(48)
    now = datetime.now(timezone.utc)  # noqa: UP017 -- Python 3.10 tests
    session.add(
        AdminSession(
            token_hash=keyed_hash(token, settings),
            admin_id=admin_id,
            is_root=is_root,
            created_at=now,
            last_seen_at=now,
            expires_at=now + timedelta(hours=settings.SESSION_TTL_HOURS),
            ip_hash=request_ip_hash(request, settings),
            user_agent_hash=request_user_agent_hash(request, settings),
        )
    )
    return token


async def get_root_session(
    session: AsyncSession, token: str | None, settings: Settings
) -> AdminSession | None:
    if not token:
        return None
    now = datetime.now(timezone.utc)  # noqa: UP017 -- Python 3.10 tests
    result = await session.scalar(
        select(AdminSession).where(
            AdminSession.token_hash == keyed_hash(token, settings),
            AdminSession.is_root.is_(True),
            AdminSession.revoked_at.is_(None),
            AdminSession.expires_at > now,
        )
    )
    if result is not None:
        result.last_seen_at = now
    return result


async def get_principal(
    session: AsyncSession, token: str | None, settings: Settings
) -> Principal | None:
    if not token:
        return None
    now = datetime.now(timezone.utc)  # noqa: UP017
    stored = await session.scalar(
        select(AdminSession).where(
            AdminSession.token_hash == keyed_hash(token, settings),
            AdminSession.revoked_at.is_(None),
            AdminSession.expires_at > now,
        )
    )
    if stored is None:
        return None
    stored.last_seen_at = now
    if stored.is_root:
        return Principal(is_root=True, session_id=stored.id)
    if stored.admin_id is None:
        return None
    admin = await session.get(Admin, stored.admin_id)
    if admin is None or not admin.is_active:
        return None
    return Principal(
        is_root=False,
        session_id=stored.id,
        admin_id=admin.id,
        role=admin.role,
        display_name=admin.display_name,
    )
