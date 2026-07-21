from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import cast

from sqlalchemy import Select, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import ModerationStatus, Traveler, Visit


@dataclass(frozen=True)
class PublicStats:
    approved_visits: int
    known_travelers: int
    distinct_locations: int
    latest_visit_at: datetime | None


def public_visit_query() -> Select[tuple[Visit]]:
    """The single privacy boundary used by public HTML and JSON routes."""
    return (
        select(Visit)
        .where(Visit.moderation_status == ModerationStatus.APPROVED)
        .options(selectinload(Visit.traveler))
        .order_by(desc(func.coalesce(Visit.approved_at, Visit.created_at)), desc(Visit.id))
    )


async def get_public_stats(session: AsyncSession) -> PublicStats:
    row = (
        await session.execute(
            select(
                func.count(Visit.id),
                func.count(func.distinct(Visit.traveler_id)),
                func.count(func.distinct(Visit.location)),
                func.max(func.coalesce(Visit.approved_at, Visit.created_at)),
            ).where(Visit.moderation_status == ModerationStatus.APPROVED)
        )
    ).one()
    return PublicStats(
        approved_visits=row[0],
        known_travelers=row[1],
        distinct_locations=row[2],
        latest_visit_at=row[3],
    )


async def list_public_visits(
    session: AsyncSession, *, page: int, page_size: int, traveler_slug: str | None = None
) -> tuple[list[Visit], int]:
    query = public_visit_query()
    count_query = select(func.count(Visit.id)).where(
        Visit.moderation_status == ModerationStatus.APPROVED
    )
    if traveler_slug:
        query = query.join(Visit.traveler).where(Traveler.public_slug == traveler_slug)
        count_query = count_query.join(Visit.traveler).where(Traveler.public_slug == traveler_slug)
    total = await session.scalar(count_query) or 0
    visits = list(
        (await session.scalars(query.offset((page - 1) * page_size).limit(page_size))).all()
    )
    return visits, total


async def get_public_visit(session: AsyncSession, public_slug: str) -> Visit | None:
    return cast(
        Visit | None,
        await session.scalar(public_visit_query().where(Visit.public_slug == public_slug)),
    )
