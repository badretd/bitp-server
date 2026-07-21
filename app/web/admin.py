from __future__ import annotations

import math
import uuid
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import distinct, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.dependencies import get_db_session, get_settings_from_request
from app.models import AdminRole, ModerationStatus, Visit
from app.services.authentication import (
    SESSION_COOKIE,
    Principal,
    get_principal,
    request_ip_hash,
)
from app.services.authorization import Permission, has_permission
from app.services.moderation import (
    ModerationError,
    QueueFilters,
    dashboard,
    get_visit_detail,
    list_queue,
    moderate_visit,
)
from app.web.admin_accounts import csrf_response, require_csrf

router = APIRouter(prefix="/admin", include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")


async def _principal(
    request: Request, session: AsyncSession, settings: Settings, permission: Permission
) -> Principal | Response:
    principal = await get_principal(session, request.cookies.get(SESSION_COOKIE), settings)
    if principal is None:
        return RedirectResponse("/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not has_permission(principal, permission):
        raise HTTPException(status_code=403)
    return principal


@router.get("", response_class=HTMLResponse)
async def admin_dashboard(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
) -> Response:
    principal = await get_principal(session, request.cookies.get(SESSION_COOKIE), settings)
    if principal is None:
        return RedirectResponse("/admin/root-login", status_code=status.HTTP_303_SEE_OTHER)
    if not has_permission(principal, Permission.VIEW_ADMIN):
        raise HTTPException(status_code=403)
    stats, recent = await dashboard(
        session,
        include_security=principal.is_root or principal.role is AdminRole.ADMIN_MANAGER,
    )
    await session.commit()
    return csrf_response(
        request,
        settings,
        "admin/dashboard.html",
        principal=principal,
        stats=stats,
        recent_events=recent,
    )


@router.get("/moderation", response_class=HTMLResponse)
async def moderation_queue(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
    page: Annotated[int, Query(ge=1)] = 1,
    status_filter: Annotated[str, Query(alias="status")] = "pending",
    date_from: date | None = None,
    date_to: date | None = None,
    has_screenshot: str = "",
    platform: Annotated[str, Query(max_length=50)] = "",
    traveler_id: str = "",
    location: Annotated[str, Query(max_length=100)] = "",
) -> Response:
    principal = await _principal(request, session, settings, Permission.VIEW_ADMIN)
    if isinstance(principal, Response):
        return principal
    try:
        selected_status = ModerationStatus(status_filter) if status_filter else None
        selected_traveler = uuid.UUID(traveler_id) if traveler_id else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid moderation filter") from exc
    if has_screenshot not in ("", "yes", "no"):
        raise HTTPException(status_code=422, detail="Invalid screenshot filter")
    filters = QueueFilters(
        status=selected_status,
        date_from=date_from,
        date_to=date_to,
        has_screenshot=None if not has_screenshot else has_screenshot == "yes",
        platform=platform or None,
        traveler_id=selected_traveler,
        location=location.strip() or None,
    )
    page_size = 20
    visits, total = await list_queue(session, filters, page=page, page_size=page_size)
    if page > 1 and not visits:
        raise HTTPException(status_code=404, detail="Queue page not found")
    platforms = list(
        (await session.scalars(select(distinct(Visit.platform)).order_by(Visit.platform))).all()
    )
    await session.commit()
    return csrf_response(
        request,
        settings,
        "admin/moderation_queue.html",
        principal=principal,
        visits=visits,
        total=total,
        page=page,
        pages=math.ceil(total / page_size),
        filters=filters,
        platforms=platforms,
    )


@router.get("/submissions/{visit_id}", response_class=HTMLResponse)
async def submission_detail(
    visit_id: uuid.UUID,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
) -> Response:
    principal = await _principal(request, session, settings, Permission.VIEW_ADMIN)
    if isinstance(principal, Response):
        return principal
    visit = await get_visit_detail(session, visit_id)
    if visit is None:
        raise HTTPException(status_code=404, detail="Submission not found")
    await session.commit()
    return csrf_response(
        request,
        settings,
        "admin/submission_detail.html",
        principal=principal,
        visit=visit,
        can_moderate=has_permission(principal, Permission.MODERATE_SUBMISSION),
    )


@router.get("/submissions/{visit_id}/screenshot", response_class=FileResponse)
async def admin_screenshot(
    visit_id: uuid.UUID,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
) -> Response:
    principal = await _principal(request, session, settings, Permission.VIEW_ADMIN)
    if isinstance(principal, Response):
        return principal
    visit = await session.get(Visit, visit_id)
    if visit is None or not visit.screenshot_storage_key:
        raise HTTPException(status_code=404, detail="Screenshot not found")
    storage_root = settings.LOCAL_STORAGE_PATH.resolve()
    target = (storage_root / visit.screenshot_storage_key).resolve()
    if storage_root not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Screenshot not found")
    await session.commit()
    return FileResponse(
        target,
        media_type="image/webp",
        headers={
            "Content-Disposition": "inline; filename=screenshot.webp",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/submissions/{visit_id}/moderate", response_class=HTMLResponse)
async def moderate(
    visit_id: uuid.UUID,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
    decision: Annotated[ModerationStatus, Form()],
    csrf_token: Annotated[str, Form()],
    rejection_reason: Annotated[str, Form()] = "",
    internal_note: Annotated[str, Form()] = "",
) -> Response:
    require_csrf(request, csrf_token, settings)
    principal = await _principal(request, session, settings, Permission.MODERATE_SUBMISSION)
    if isinstance(principal, Response):
        return principal
    try:
        visit, changed = await moderate_visit(
            session,
            principal,
            visit_id,
            decision,
            rejection_reason=rejection_reason,
            internal_note=internal_note,
            ip_hash=request_ip_hash(request, settings),
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Submission not found") from exc
    except ModerationError as exc:
        await session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await session.commit()
    if request.headers.get("HX-Request") == "true":
        return templates.TemplateResponse(
            request=request,
            name="admin/_moderation_result.html",
            context={"visit": visit, "changed": changed},
        )
    return RedirectResponse(f"/admin/submissions/{visit_id}", status_code=303)
