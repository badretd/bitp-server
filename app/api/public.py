from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_db_session
from app.models import Visit
from app.services.public_journey import get_public_stats, get_public_visit, list_public_visits

router = APIRouter(prefix="/public", tags=["public journey"])


class PublicStatsResponse(BaseModel):
    approved_visit_count: int
    known_traveler_count: int
    distinct_approved_location_count: int
    latest_approved_visit_at: datetime | None


class PublicVisitResponse(BaseModel):
    public_slug: str
    traveler_public_slug: str
    location: str
    note: str
    visited_at: datetime
    screenshot_url: str | None


class PublicVisitListResponse(BaseModel):
    items: list[PublicVisitResponse]
    page: int
    page_size: int
    total: int
    pages: int


class PublicTravelerResponse(BaseModel):
    public_slug: str
    approved_visit_count: int
    visits: list[PublicVisitResponse]


def serialize_visit(visit: Visit) -> PublicVisitResponse:
    return PublicVisitResponse(
        public_slug=visit.public_slug,
        traveler_public_slug=visit.traveler.public_slug,
        location=visit.location,
        note=visit.note,
        visited_at=visit.approved_at or visit.created_at,
        screenshot_url=(
            f"/journey/{visit.public_slug}/screenshot" if visit.screenshot_storage_key else None
        ),
    )


@router.get("/stats", response_model=PublicStatsResponse)
async def stats(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> PublicStatsResponse:
    values = await get_public_stats(session)
    return PublicStatsResponse(
        approved_visit_count=values.approved_visits,
        known_traveler_count=values.known_travelers,
        distinct_approved_location_count=values.distinct_locations,
        latest_approved_visit_at=values.latest_visit_at,
    )


@router.get("/visits", response_model=PublicVisitListResponse)
async def visits(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
    traveler: Annotated[str | None, Query(min_length=1, max_length=32)] = None,
) -> PublicVisitListResponse:
    items, total = await list_public_visits(
        session, page=page, page_size=page_size, traveler_slug=traveler
    )
    return PublicVisitListResponse(
        items=[serialize_visit(item) for item in items],
        page=page,
        page_size=page_size,
        total=total,
        pages=(total + page_size - 1) // page_size,
    )


@router.get("/visits/{public_slug}", response_model=PublicVisitResponse)
async def visit(
    public_slug: str, session: Annotated[AsyncSession, Depends(get_db_session)]
) -> PublicVisitResponse:
    item = await get_public_visit(session, public_slug)
    if item is None:
        raise HTTPException(status_code=404, detail="Visit not found")
    return serialize_visit(item)


@router.get("/travelers/{public_slug}", response_model=PublicTravelerResponse)
async def traveler(
    public_slug: str, session: Annotated[AsyncSession, Depends(get_db_session)]
) -> PublicTravelerResponse:
    items, total = await list_public_visits(
        session, page=1, page_size=50, traveler_slug=public_slug
    )
    if total == 0:
        raise HTTPException(status_code=404, detail="Traveler not found")
    return PublicTravelerResponse(
        public_slug=public_slug,
        approved_visit_count=total,
        visits=[serialize_visit(item) for item in items],
    )
