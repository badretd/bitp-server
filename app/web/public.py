from __future__ import annotations

import math
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.dependencies import get_db_session, get_settings_from_request
from app.services.public_journey import get_public_stats, get_public_visit, list_public_visits

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")


@router.get("/", response_class=HTMLResponse)
async def home(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
) -> Response:
    stats = await get_public_stats(session)
    visits, _ = await list_public_visits(session, page=1, page_size=4)
    return templates.TemplateResponse(
        request=request,
        name="public/home.html",
        context={
            "stats": stats,
            "latest_visit": visits[0] if visits else None,
            "recent_visits": visits[1:],
            "download_url": settings.BITP_DOWNLOAD_URL,
        },
    )


@router.get("/journey", response_class=HTMLResponse)
async def journey(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[int, Query(ge=1)] = 1,
) -> Response:
    page_size = 12
    visits, total = await list_public_visits(session, page=page, page_size=page_size)
    pages = math.ceil(total / page_size)
    if page > 1 and not visits:
        raise HTTPException(status_code=404, detail="Journey page not found")
    return templates.TemplateResponse(
        request=request,
        name="public/journey.html",
        context={"visits": visits, "page": page, "pages": pages, "total": total},
    )


@router.get("/journey/{public_slug}", response_class=HTMLResponse)
async def visit(
    public_slug: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    item = await get_public_visit(session, public_slug)
    if item is None:
        raise HTTPException(status_code=404, detail="Visit not found")
    return templates.TemplateResponse(
        request=request, name="public/visit.html", context={"visit": item}
    )


@router.get("/journey/{public_slug}/screenshot", response_class=FileResponse)
async def screenshot(
    public_slug: str,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
) -> Response:
    item = await get_public_visit(session, public_slug)
    if item is None or not item.screenshot_storage_key:
        raise HTTPException(status_code=404, detail="Screenshot not found")
    storage_root = settings.LOCAL_STORAGE_PATH.resolve()
    target = (storage_root / item.screenshot_storage_key).resolve()
    if storage_root not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Screenshot not found")
    return FileResponse(
        target,
        media_type="image/webp",
        headers={
            "Content-Disposition": "inline; filename=screenshot.webp",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "public, max-age=3600",
        },
    )
