from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import cast

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.models import Admin, AdminInvitation, AdminRole
from app.services.authentication import Principal, hash_password
from app.services.authorization import can_invite_role


class InvitationError(ValueError):
    pass


def invitation_hash(token: str, settings: Settings) -> str:
    secret = settings.INVITATION_SIGNING_SECRET.get_secret_value().encode()
    return hmac.new(secret, token.encode(), hashlib.sha256).hexdigest()


async def create_invitation(
    session: AsyncSession,
    settings: Settings,
    principal: Principal,
    *,
    email: str,
    role: AdminRole,
    display_name: str | None = None,
    ttl_hours: int | None = None,
) -> tuple[AdminInvitation, str]:
    if not can_invite_role(principal, role):
        raise PermissionError("role cannot be invited")
    token = secrets.token_urlsafe(48)
    invitation = AdminInvitation(
        email=email.strip().lower(),
        display_name=display_name.strip() if display_name else None,
        role=role,
        token_hash=invitation_hash(token, settings),
        invited_by_admin_id=principal.admin_id,
        invited_by_root=principal.is_root,
        expires_at=datetime.now(timezone.utc)  # noqa: UP017
        + timedelta(hours=ttl_hours or settings.INVITATION_TTL_HOURS),
    )
    session.add(invitation)
    await session.flush()
    return invitation, token


async def find_valid_invitation(
    session: AsyncSession, settings: Settings, token: str, *, lock: bool = False
) -> AdminInvitation | None:
    now = datetime.now(timezone.utc)  # noqa: UP017
    statement = select(AdminInvitation).where(
        AdminInvitation.token_hash == invitation_hash(token, settings),
        AdminInvitation.accepted_at.is_(None),
        AdminInvitation.revoked_at.is_(None),
        AdminInvitation.expires_at > now,
    )
    if lock:
        statement = statement.with_for_update()
    return cast(AdminInvitation | None, await session.scalar(statement))


async def accept_invitation(
    session: AsyncSession,
    settings: Settings,
    token: str,
    *,
    display_name: str,
    password: str,
) -> Admin:
    invitation = await find_valid_invitation(session, settings, token, lock=True)
    if invitation is None:
        raise InvitationError("invitation is unavailable")
    if await session.scalar(select(Admin.id).where(Admin.email == invitation.email)):
        raise InvitationError("invitation is unavailable")
    admin = Admin(
        email=invitation.email,
        display_name=display_name.strip(),
        password_hash=hash_password(password),
        role=invitation.role,
        invited_by_admin_id=invitation.invited_by_admin_id,
        created_by_root=invitation.invited_by_root,
    )
    session.add(admin)
    invitation.accepted_at = datetime.now(timezone.utc)  # noqa: UP017
    await session.flush()
    return admin
