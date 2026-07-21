from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.dependencies import get_db_session, get_settings_from_request
from app.models import ActorType, AdminSession, utc_now
from app.services.authentication import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    create_csrf_token,
    create_root_session,
    get_principal,
    get_root_session,
    record_audit,
    request_ip_hash,
    root_login_is_limited,
    root_secret_matches,
    valid_csrf_token,
)

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")


def _set_csrf_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        CSRF_COOKIE,
        token,
        httponly=True,
        secure=settings.SESSION_COOKIE_SECURE,
        samesite=settings.SESSION_COOKIE_SAMESITE,
        max_age=3600,
        path="/admin",
    )


def _login_response(
    request: Request, settings: Settings, *, error: str | None = None, status_code: int = 200
) -> Response:
    csrf_token = create_csrf_token(settings)
    response = templates.TemplateResponse(
        request=request,
        name="auth/root_login.html",
        context={"csrf_token": csrf_token, "error": error},
        status_code=status_code,
    )
    _set_csrf_cookie(response, csrf_token, settings)
    return response


@router.get("/admin/root-login", response_class=HTMLResponse)
async def root_login_form(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
) -> Response:
    active = await get_root_session(session, request.cookies.get(SESSION_COOKIE), settings)
    if active:
        await session.commit()
        return RedirectResponse("/admin", status_code=status.HTTP_303_SEE_OTHER)
    return _login_response(request, settings)


@router.post("/admin/root-login", response_class=HTMLResponse)
async def root_login(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
    root_secret: Annotated[str, Form()],
    csrf_token: Annotated[str, Form()],
) -> Response:
    if not valid_csrf_token(request.cookies.get(CSRF_COOKIE), csrf_token, settings):
        raise HTTPException(status_code=403, detail="Invalid form submission")

    ip_hash = request_ip_hash(request, settings)
    if await root_login_is_limited(session, ip_hash):
        await record_audit(
            session,
            actor_type=ActorType.ANONYMOUS,
            action="root.login.rate_limited",
            ip_hash=ip_hash,
        )
        await session.commit()
        return _login_response(
            request,
            settings,
            error="Authentication failed. Please try again later.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    if not settings.ROOT_LOGIN_ENABLED or not root_secret_matches(root_secret, settings):
        await record_audit(
            session,
            actor_type=ActorType.ANONYMOUS,
            action="root.login.failed",
            ip_hash=ip_hash,
            metadata={"login_enabled": settings.ROOT_LOGIN_ENABLED},
        )
        await session.commit()
        return _login_response(
            request,
            settings,
            error="Authentication failed. Check your credentials and try again.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    token = await create_root_session(session, request, settings)
    await record_audit(
        session, actor_type=ActorType.ROOT, action="root.login.succeeded", ip_hash=ip_hash
    )
    await session.commit()
    response = RedirectResponse("/admin", status_code=status.HTTP_303_SEE_OTHER)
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


@router.get("/admin", response_class=HTMLResponse)
async def admin_home(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
) -> Response:
    principal = await get_principal(session, request.cookies.get(SESSION_COOKIE), settings)
    if principal is None:
        return RedirectResponse("/admin/root-login", status_code=status.HTTP_303_SEE_OTHER)
    await session.commit()
    csrf_token = create_csrf_token(settings)
    response = templates.TemplateResponse(
        request=request,
        name="auth/root_home.html",
        context={"csrf_token": csrf_token, "principal": principal},
    )
    _set_csrf_cookie(response, csrf_token, settings)
    return response


@router.post("/admin/logout")
async def logout(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
    csrf_token: Annotated[str, Form()],
) -> Response:
    if not valid_csrf_token(request.cookies.get(CSRF_COOKIE), csrf_token, settings):
        raise HTTPException(status_code=403, detail="Invalid form submission")
    principal = await get_principal(session, request.cookies.get(SESSION_COOKIE), settings)
    if principal is not None:
        active = await session.get(AdminSession, principal.session_id)
        if active is not None:
            active.revoked_at = utc_now()
        await record_audit(
            session,
            actor_type=ActorType.ROOT if principal.is_root else ActorType.ADMIN,
            actor_admin_id=principal.admin_id,
            action="root.logout" if principal.is_root else "admin.logout",
            ip_hash=request_ip_hash(request, settings),
        )
        await session.commit()
    response = RedirectResponse("/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(SESSION_COOKIE, path="/admin")
    response.delete_cookie(CSRF_COOKIE, path="/admin")
    return response
