from __future__ import annotations

import uuid
from datetime import timezone
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.config import Settings
from app.dependencies import get_db_session, get_settings_from_request
from app.models import ActorType, Admin, AdminInvitation, AdminRole, AuditLog, utc_now
from app.services.admin_management import (
    AdminManagementError,
    change_role,
    revoke_sessions,
    set_active,
)
from app.services.authentication import (
    SESSION_COOKIE,
    Principal,
    get_principal,
    record_audit,
    request_ip_hash,
)
from app.services.authorization import (
    Permission,
    can_assign_role,
    can_invite_role,
    can_manage_admin,
    has_permission,
)
from app.web.admin_accounts import csrf_response, require_csrf

router = APIRouter(prefix="/admin", include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")


def invitation_is_active(invitation: AdminInvitation) -> bool:
    expires_at = invitation.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)  # noqa: UP017 -- Python 3.10 tests
    return (
        invitation.accepted_at is None and invitation.revoked_at is None and expires_at > utc_now()
    )


async def management_principal(
    request: Request, session: AsyncSession, settings: Settings
) -> Principal | Response:
    principal = await get_principal(session, request.cookies.get(SESSION_COOKIE), settings)
    if principal is None:
        return RedirectResponse("/admin/login", status_code=303)
    if not has_permission(principal, Permission.MANAGE_ADMINS):
        raise HTTPException(status_code=403)
    return principal


@router.get("/admins", response_class=HTMLResponse)
async def admin_list(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
) -> Response:
    principal = await management_principal(request, session, settings)
    if isinstance(principal, Response):
        return principal
    inviter = aliased(Admin)
    rows = (
        await session.execute(
            select(Admin, inviter.display_name)
            .outerjoin(inviter, Admin.invited_by_admin_id == inviter.id)
            .order_by(Admin.created_at.desc(), Admin.id)
        )
    ).all()
    invitations = list(
        (
            await session.scalars(
                select(AdminInvitation)
                .where(AdminInvitation.accepted_at.is_(None))
                .order_by(AdminInvitation.created_at.desc())
            )
        ).all()
    )
    await session.commit()
    return csrf_response(
        request,
        settings,
        "admin/admin_list.html",
        principal=principal,
        admin_rows=rows,
        invitations=invitations,
        roles=list(AdminRole),
        invitation_is_active=invitation_is_active,
        can_manage_admin=can_manage_admin,
        can_assign_role=can_assign_role,
        can_invite_role=can_invite_role,
    )


async def audit_change(
    session: AsyncSession,
    request: Request,
    settings: Settings,
    principal: Principal,
    action: str,
    target_id: uuid.UUID,
    metadata: dict[str, object],
) -> None:
    await record_audit(
        session,
        actor_type=ActorType.ROOT if principal.is_root else ActorType.ADMIN,
        actor_admin_id=principal.admin_id,
        action=action,
        target_type="admin",
        target_id=target_id,
        ip_hash=request_ip_hash(request, settings),
        metadata=metadata,
    )


@router.post("/admins/{admin_id}/role")
async def update_role(
    admin_id: uuid.UUID,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
    role: Annotated[AdminRole, Form()],
    csrf_token: Annotated[str, Form()],
) -> Response:
    require_csrf(request, csrf_token, settings)
    principal = await management_principal(request, session, settings)
    if isinstance(principal, Response):
        return principal
    try:
        existing = await session.get(Admin, admin_id)
        if existing is None:
            raise LookupError("administrator not found")
        old_role = existing.role
        result = await change_role(session, principal, admin_id, role)
    except LookupError as exc:
        raise HTTPException(status_code=404) from exc
    except (PermissionError, ValueError) as exc:
        raise HTTPException(status_code=403) from exc
    if result.changed:
        await audit_change(
            session,
            request,
            settings,
            principal,
            "admin.role_changed",
            admin_id,
            {"previous_role": old_role.value, "new_role": role.value},
        )
    await session.commit()
    return RedirectResponse("/admin/admins", status_code=303)


@router.post("/admins/{admin_id}/active")
async def update_active(
    admin_id: uuid.UUID,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
    active: Annotated[bool, Form()],
    csrf_token: Annotated[str, Form()],
    confirm_last_manager: Annotated[bool, Form()] = False,
) -> Response:
    require_csrf(request, csrf_token, settings)
    principal = await management_principal(request, session, settings)
    if isinstance(principal, Response):
        return principal
    try:
        result = await set_active(
            session,
            principal,
            admin_id,
            active=active,
            confirm_last_manager=principal.is_root and confirm_last_manager,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403) from exc
    except AdminManagementError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if result.changed:
        await audit_change(
            session,
            request,
            settings,
            principal,
            "admin.reactivated" if active else "admin.disabled",
            admin_id,
            {"sessions_revoked": result.sessions_revoked},
        )
    await session.commit()
    return RedirectResponse("/admin/admins", status_code=303)


@router.post("/admins/{admin_id}/sessions/revoke")
async def revoke_admin_sessions(
    admin_id: uuid.UUID,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
    csrf_token: Annotated[str, Form()],
) -> Response:
    require_csrf(request, csrf_token, settings)
    principal = await management_principal(request, session, settings)
    if isinstance(principal, Response):
        return principal
    try:
        count = await revoke_sessions(session, principal, admin_id)
    except LookupError as exc:
        raise HTTPException(status_code=404) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403) from exc
    await audit_change(
        session,
        request,
        settings,
        principal,
        "admin.sessions_revoked",
        admin_id,
        {"sessions_revoked": count},
    )
    await session.commit()
    return RedirectResponse("/admin/admins", status_code=303)


@router.post("/invitations/{invitation_id}/revoke")
async def revoke_invitation(
    invitation_id: uuid.UUID,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
    csrf_token: Annotated[str, Form()],
) -> Response:
    require_csrf(request, csrf_token, settings)
    principal = await management_principal(request, session, settings)
    if isinstance(principal, Response):
        return principal
    invitation = await session.get(AdminInvitation, invitation_id)
    if invitation is None:
        raise HTTPException(status_code=404)
    if not can_invite_role(principal, invitation.role):
        raise HTTPException(status_code=403)
    if invitation.accepted_at is not None or invitation.revoked_at is not None:
        raise HTTPException(status_code=409, detail="Invitation is no longer active")
    invitation.revoked_at = utc_now()
    await record_audit(
        session,
        actor_type=ActorType.ROOT if principal.is_root else ActorType.ADMIN,
        actor_admin_id=principal.admin_id,
        action="invitation.revoked",
        target_type="admin_invitation",
        target_id=invitation.id,
        ip_hash=request_ip_hash(request, settings),
        metadata={"role": invitation.role.value},
    )
    await session.commit()
    return RedirectResponse("/admin/admins", status_code=303)


@router.get("/admins/{admin_id}/audit", response_class=HTMLResponse)
async def admin_audit(
    admin_id: uuid.UUID,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
) -> Response:
    principal = await management_principal(request, session, settings)
    if isinstance(principal, Response):
        return principal
    admin = await session.get(Admin, admin_id)
    if admin is None:
        raise HTTPException(status_code=404)
    if not can_manage_admin(principal, admin.id, admin.role):
        raise HTTPException(status_code=403)
    events = list(
        (
            await session.scalars(
                select(AuditLog)
                .where((AuditLog.target_id == admin.id) | (AuditLog.actor_admin_id == admin.id))
                .order_by(AuditLog.created_at.desc())
                .limit(100)
            )
        ).all()
    )
    await session.commit()
    return csrf_response(
        request,
        settings,
        "admin/admin_audit.html",
        principal=principal,
        admin=admin,
        events=events,
    )
