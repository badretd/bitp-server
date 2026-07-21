from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.dependencies import get_db_session, get_settings_from_request
from app.models import ActorType, Admin, AdminRole, AuditLog
from app.services.authentication import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    create_csrf_token,
    create_session,
    dummy_password_hash,
    get_principal,
    record_audit,
    request_ip_hash,
    valid_csrf_token,
    verify_password,
)
from app.services.authorization import Permission, has_permission
from app.services.invitations import (
    InvitationError,
    accept_invitation,
    create_invitation,
    find_valid_invitation,
)

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")
LOGIN_LIMIT = 8
INVITATION_ACCEPT_LIMIT = 10
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def csrf_response(request: Request, settings: Settings, name: str, **context: object) -> Response:
    csrf = create_csrf_token(settings)
    response = templates.TemplateResponse(
        request=request, name=name, context={"csrf_token": csrf, **context}
    )
    response.set_cookie(
        CSRF_COOKIE,
        csrf,
        httponly=True,
        secure=settings.SESSION_COOKIE_SECURE,
        samesite=settings.SESSION_COOKIE_SAMESITE,
        max_age=3600,
        path="/admin",
    )
    return response


def require_csrf(request: Request, token: str, settings: Settings) -> None:
    if not valid_csrf_token(request.cookies.get(CSRF_COOKIE), token, settings):
        raise HTTPException(status_code=403, detail="Invalid form submission")


@router.get("/admin/login", response_class=HTMLResponse)
async def login_form(
    request: Request, settings: Annotated[Settings, Depends(get_settings_from_request)]
) -> Response:
    return csrf_response(request, settings, "auth/admin_login.html")


@router.post("/admin/login", response_class=HTMLResponse)
async def login(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
    email: Annotated[str, Form()],
    password: Annotated[str, Form()],
    csrf_token: Annotated[str, Form()],
) -> Response:
    require_csrf(request, csrf_token, settings)
    ip_hash = request_ip_hash(request, settings)
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=15)  # noqa: UP017
    failures = await session.scalar(
        select(func.count(AuditLog.id)).where(
            AuditLog.action == "admin.login.failed",
            AuditLog.ip_hash == ip_hash,
            AuditLog.created_at >= cutoff,
        )
    )
    admin = await session.scalar(select(Admin).where(Admin.email == email.strip().lower()))
    password_valid = verify_password(
        admin.password_hash if admin else dummy_password_hash, password
    )
    valid = bool(admin and admin.is_active and password_valid)
    if (failures or 0) >= LOGIN_LIMIT or not valid:
        await record_audit(
            session, actor_type=ActorType.ANONYMOUS, action="admin.login.failed", ip_hash=ip_hash
        )
        await session.commit()
        response = csrf_response(
            request, settings, "auth/admin_login.html", error="Authentication failed."
        )
        response.status_code = 429 if (failures or 0) >= LOGIN_LIMIT else 401
        return response
    assert admin is not None
    token = await create_session(session, request, settings, admin_id=admin.id)
    admin.last_login_at = datetime.now(timezone.utc)  # noqa: UP017
    await record_audit(
        session,
        actor_type=ActorType.ADMIN,
        actor_admin_id=admin.id,
        action="admin.login.succeeded",
        ip_hash=ip_hash,
    )
    await session.commit()
    response = RedirectResponse("/admin", status_code=303)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        secure=settings.SESSION_COOKIE_SECURE,
        samesite=settings.SESSION_COOKIE_SAMESITE,
        max_age=settings.SESSION_TTL_HOURS * 3600,
        path="/admin",
    )
    response.delete_cookie(CSRF_COOKIE, path="/admin")
    return response


@router.get("/admin/invitations/new", response_class=HTMLResponse)
async def invitation_form(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
) -> Response:
    principal = await get_principal(session, request.cookies.get(SESSION_COOKIE), settings)
    if principal is None:
        return RedirectResponse("/admin/login", status_code=303)
    if not has_permission(principal, Permission.INVITE_ADMIN):
        raise HTTPException(status_code=403)
    await session.commit()
    roles = list(AdminRole) if principal.is_root else [AdminRole.MODERATOR, AdminRole.VIEWER]
    return csrf_response(request, settings, "auth/invite_admin.html", roles=roles)


@router.post("/admin/invitations/new", response_class=HTMLResponse)
async def invite(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
    email: Annotated[str, Form()],
    role: Annotated[AdminRole, Form()],
    display_name: Annotated[str, Form()] = "",
    expiration_hours: Annotated[int | None, Form(ge=1, le=720)] = None,
    csrf_token: Annotated[str, Form()] = "",
) -> Response:
    require_csrf(request, csrf_token, settings)
    principal = await get_principal(session, request.cookies.get(SESSION_COOKIE), settings)
    if principal is None or not has_permission(principal, Permission.INVITE_ADMIN):
        raise HTTPException(status_code=403)
    if not EMAIL_RE.fullmatch(email.strip()) or len(email) > 320:
        raise HTTPException(status_code=422, detail="Invalid email")
    try:
        invitation, token = await create_invitation(
            session,
            settings,
            principal,
            email=email,
            role=role,
            display_name=display_name,
            ttl_hours=expiration_hours,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403) from exc
    await record_audit(
        session,
        actor_type=ActorType.ROOT if principal.is_root else ActorType.ADMIN,
        actor_admin_id=principal.admin_id,
        action="invitation.created",
        target_type="admin_invitation",
        target_id=invitation.id,
        ip_hash=request_ip_hash(request, settings),
        metadata={"role": role.value},
    )
    await session.commit()
    url = f"{str(settings.APP_BASE_URL).rstrip('/')}/admin/invitations/{token}"
    return csrf_response(request, settings, "auth/invitation_created.html", invitation_url=url)


@router.get("/admin/invitations/{token}", response_class=HTMLResponse)
async def accept_form(
    token: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
) -> Response:
    invitation = await find_valid_invitation(session, settings, token)
    if invitation is None:
        raise HTTPException(status_code=404, detail="Invitation unavailable")
    return csrf_response(
        request, settings, "auth/accept_invitation.html", token=token, invitation=invitation
    )


@router.post("/admin/invitations/{token}", response_class=HTMLResponse)
async def accept(
    token: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
    display_name: Annotated[str, Form()],
    password: Annotated[str, Form()],
    password_confirmation: Annotated[str, Form()],
    csrf_token: Annotated[str, Form()],
) -> Response:
    require_csrf(request, csrf_token, settings)
    ip_hash = request_ip_hash(request, settings)
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=15)  # noqa: UP017
    failures = await session.scalar(
        select(func.count(AuditLog.id)).where(
            AuditLog.action == "invitation.acceptance.failed",
            AuditLog.ip_hash == ip_hash,
            AuditLog.created_at >= cutoff,
        )
    )
    if (failures or 0) >= INVITATION_ACCEPT_LIMIT:
        raise HTTPException(status_code=429, detail="Invitation unavailable")
    if (
        not 2 <= len(display_name.strip()) <= 100
        or len(password) < 12
        or password != password_confirmation
    ):
        raise HTTPException(status_code=422, detail="Invalid account details")
    try:
        admin = await accept_invitation(
            session, settings, token, display_name=display_name, password=password
        )
    except InvitationError as exc:
        await record_audit(
            session,
            actor_type=ActorType.ANONYMOUS,
            action="invitation.acceptance.failed",
            ip_hash=ip_hash,
        )
        await session.commit()
        raise HTTPException(status_code=404, detail="Invitation unavailable") from exc
    session_token = await create_session(session, request, settings, admin_id=admin.id)
    await record_audit(
        session,
        actor_type=ActorType.ADMIN,
        actor_admin_id=admin.id,
        action="invitation.accepted",
        target_type="admin",
        target_id=admin.id,
        ip_hash=ip_hash,
    )
    await session.commit()
    response = RedirectResponse("/admin", status_code=status.HTTP_303_SEE_OTHER)
    response.set_cookie(
        SESSION_COOKIE,
        session_token,
        httponly=True,
        secure=settings.SESSION_COOKIE_SECURE,
        samesite=settings.SESSION_COOKIE_SAMESITE,
        max_age=settings.SESSION_TTL_HOURS * 3600,
        path="/admin",
    )
    return response
