from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from typing import cast

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    ActorType,
    Admin,
    AdminInvitation,
    AuditLog,
    ModerationEvent,
    ModerationStatus,
    Visit,
)
from app.services.authentication import Principal, record_audit
from app.services.authorization import Permission, has_permission


class ModerationError(ValueError):
    pass


@dataclass(frozen=True)
class DashboardStats:
    pending: int
    approved: int
    rejected: int
    submitted_today: int
    active_admins: int
    outstanding_invitations: int
    recent_failed_logins: int | None


@dataclass(frozen=True)
class QueueFilters:
    status: ModerationStatus | None = ModerationStatus.PENDING
    date_from: date | None = None
    date_to: date | None = None
    has_screenshot: bool | None = None
    platform: str | None = None
    traveler_id: uuid.UUID | None = None
    location: str | None = None


def _filtered_query(filters: QueueFilters) -> Select[tuple[Visit]]:
    query = select(Visit)
    if filters.status is not None:
        query = query.where(Visit.moderation_status == filters.status)
    if filters.date_from:
        query = query.where(
            Visit.created_at >= datetime.combine(filters.date_from, time.min, timezone.utc)  # noqa: UP017
        )
    if filters.date_to:
        query = query.where(
            Visit.created_at <= datetime.combine(filters.date_to, time.max, timezone.utc)  # noqa: UP017
        )
    if filters.has_screenshot is not None:
        query = query.where(
            Visit.screenshot_storage_key.is_not(None)
            if filters.has_screenshot
            else Visit.screenshot_storage_key.is_(None)
        )
    if filters.platform:
        query = query.where(Visit.platform == filters.platform)
    if filters.traveler_id:
        query = query.where(Visit.traveler_id == filters.traveler_id)
    if filters.location:
        query = query.where(Visit.location.ilike(f"%{filters.location}%"))
    return query


async def list_queue(
    session: AsyncSession, filters: QueueFilters, *, page: int, page_size: int
) -> tuple[list[Visit], int]:
    filtered = _filtered_query(filters)
    total = await session.scalar(select(func.count()).select_from(filtered.subquery())) or 0
    ordering = (
        (Visit.created_at.asc(), Visit.id.asc())
        if filters.status in (None, ModerationStatus.PENDING)
        else (Visit.created_at.desc(), Visit.id.desc())
    )
    query = (
        filtered.options(selectinload(Visit.traveler))
        .order_by(*ordering)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list((await session.scalars(query)).all()), total


async def get_visit_detail(session: AsyncSession, visit_id: uuid.UUID) -> Visit | None:
    return cast(
        Visit | None,
        await session.scalar(
            select(Visit)
            .where(Visit.id == visit_id)
            .options(
                selectinload(Visit.traveler),
                selectinload(Visit.moderation_events).selectinload(ModerationEvent.moderator),
            )
        ),
    )


async def dashboard(
    session: AsyncSession, *, include_security: bool
) -> tuple[DashboardStats, list[ModerationEvent]]:
    now = datetime.now(timezone.utc)  # noqa: UP017
    start_today = datetime.combine(now.date(), time.min, timezone.utc)  # noqa: UP017
    count_rows = (
        await session.execute(
            select(Visit.moderation_status, func.count(Visit.id)).group_by(Visit.moderation_status)
        )
    ).all()
    counts: dict[ModerationStatus, int] = {status: count for status, count in count_rows}
    active_admins = (
        await session.scalar(select(func.count(Admin.id)).where(Admin.is_active.is_(True))) or 0
    )
    invitations = (
        await session.scalar(
            select(func.count(AdminInvitation.id)).where(
                AdminInvitation.accepted_at.is_(None),
                AdminInvitation.revoked_at.is_(None),
                AdminInvitation.expires_at > now,
            )
        )
        or 0
    )
    failed: int | None = None
    if include_security:
        failed = (
            await session.scalar(
                select(func.count(AuditLog.id)).where(
                    AuditLog.action.in_(("root.login.failed", "admin.login.failed")),
                    AuditLog.created_at >= start_today,
                )
            )
            or 0
        )
    recent = list(
        (
            await session.scalars(
                select(ModerationEvent)
                .options(
                    selectinload(ModerationEvent.visit),
                    selectinload(ModerationEvent.moderator),
                )
                .order_by(ModerationEvent.created_at.desc())
                .limit(8)
            )
        ).all()
    )
    return (
        DashboardStats(
            pending=counts.get(ModerationStatus.PENDING, 0),
            approved=counts.get(ModerationStatus.APPROVED, 0),
            rejected=counts.get(ModerationStatus.REJECTED, 0),
            submitted_today=await session.scalar(
                select(func.count(Visit.id)).where(Visit.created_at >= start_today)
            )
            or 0,
            active_admins=active_admins,
            outstanding_invitations=invitations,
            recent_failed_logins=failed,
        ),
        recent,
    )


async def moderate_visit(
    session: AsyncSession,
    principal: Principal,
    visit_id: uuid.UUID,
    new_status: ModerationStatus,
    *,
    rejection_reason: str = "",
    internal_note: str = "",
    ip_hash: str | None = None,
) -> tuple[Visit, bool]:
    if not has_permission(principal, Permission.MODERATE_SUBMISSION):
        raise PermissionError("Moderation permission required")
    if new_status not in (ModerationStatus.APPROVED, ModerationStatus.REJECTED):
        raise ModerationError("Unsupported moderation status")
    reason = rejection_reason.strip()
    note = internal_note.strip()
    if new_status is ModerationStatus.REJECTED and not reason:
        raise ModerationError("A rejection reason is required")
    if len(reason) > 500 or len(note) > 1000:
        raise ModerationError("Moderation text is too long")

    visit = await session.scalar(select(Visit).where(Visit.id == visit_id).with_for_update())
    if visit is None:
        raise LookupError("Visit not found")
    if visit.moderation_status is new_status:
        return visit, False

    previous = visit.moderation_status
    now = datetime.now(timezone.utc)  # noqa: UP017
    visit.moderation_status = new_status
    visit.moderated_by_admin_id = principal.admin_id
    visit.moderated_by_root = principal.is_root
    if new_status is ModerationStatus.APPROVED:
        visit.approved_at = now
        visit.rejected_at = None
        visit.rejection_reason = None
    else:
        visit.rejected_at = now
        visit.approved_at = None
        visit.rejection_reason = reason
    session.add(
        ModerationEvent(
            visit_id=visit.id,
            previous_status=previous,
            new_status=new_status,
            moderator_admin_id=principal.admin_id,
            performed_by_root=principal.is_root,
            internal_note=note or None,
            created_at=now,
        )
    )
    await record_audit(
        session,
        actor_type=ActorType.ROOT if principal.is_root else ActorType.ADMIN,
        actor_admin_id=principal.admin_id,
        action=f"submission.{new_status.value}",
        target_type="visit",
        target_id=visit.id,
        ip_hash=ip_hash,
        metadata={"previous_status": previous.value, "new_status": new_status.value},
    )
    return visit, True
