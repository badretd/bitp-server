from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, BigInteger, DateTime, Enum, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)  # noqa: UP017 -- runtime also supports Python 3.10


class ModerationStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ActorType(str, enum.Enum):
    ROOT = "root"
    ADMIN = "admin"
    ANONYMOUS = "anonymous"
    SYSTEM = "system"


class AdminRole(str, enum.Enum):
    ADMIN_MANAGER = "admin_manager"
    MODERATOR = "moderator"
    VIEWER = "viewer"


class Admin(Base):
    __tablename__ = "admins"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(512))
    role: Mapped[AdminRole] = mapped_column(
        Enum(AdminRole, name="admin_role", values_callable=lambda e: [x.value for x in e]),
        index=True,
    )
    is_active: Mapped[bool] = mapped_column(default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invited_by_admin_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("admins.id"), index=True
    )
    created_by_root: Mapped[bool] = mapped_column(default=False)


class AdminInvitation(Base):
    __tablename__ = "admin_invitations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), index=True)
    display_name: Mapped[str | None] = mapped_column(String(100))
    role: Mapped[AdminRole] = mapped_column(
        Enum(AdminRole, name="admin_role", values_callable=lambda e: [x.value for x in e]),
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    invited_by_admin_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("admins.id"), index=True
    )
    invited_by_root: Mapped[bool] = mapped_column(default=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class AdminSession(Base):
    __tablename__ = "admin_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    admin_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("admins.id"), index=True)
    is_root: Mapped[bool] = mapped_column(default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user_agent_hash: Mapped[str | None] = mapped_column(String(64))
    ip_hash: Mapped[str | None] = mapped_column(String(64), index=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    actor_type: Mapped[ActorType] = mapped_column(
        Enum(ActorType, name="actor_type", values_callable=lambda e: [x.value for x in e]),
        index=True,
    )
    actor_admin_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, index=True)
    action: Mapped[str] = mapped_column(String(100), index=True)
    target_type: Mapped[str | None] = mapped_column(String(100))
    target_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    audit_metadata: Mapped[dict[str, object]] = mapped_column("metadata", JSON, default=dict)
    ip_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )


class Traveler(Base):
    __tablename__ = "travelers"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    public_slug: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    visit_count: Mapped[int] = mapped_column(Integer, default=0)

    visits: Mapped[list[Visit]] = relationship(back_populates="traveler")


class Visit(Base):
    __tablename__ = "visits"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    client_submission_id: Mapped[uuid.UUID] = mapped_column(Uuid, unique=True, index=True)
    traveler_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("travelers.id"), index=True)
    location: Mapped[str] = mapped_column(String(100))
    note: Mapped[str] = mapped_column(Text)
    screenshot_storage_key: Mapped[str | None] = mapped_column(String(500))
    screenshot_original_filename: Mapped[str | None] = mapped_column(String(255))
    screenshot_content_type: Mapped[str | None] = mapped_column(String(50))
    screenshot_size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    screenshot_sha256: Mapped[str | None] = mapped_column(String(64))
    submission_fingerprint: Mapped[str] = mapped_column(String(64))
    client_version: Mapped[str] = mapped_column(String(50))
    platform: Mapped[str] = mapped_column(String(50))
    moderation_status: Mapped[ModerationStatus] = mapped_column(
        Enum(
            ModerationStatus,
            name="moderation_status",
            values_callable=lambda e: [x.value for x in e],
        ),
        default=ModerationStatus.PENDING,
        index=True,
    )
    public_slug: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    moderated_by_admin_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    moderated_by_root: Mapped[bool] = mapped_column(default=False)
    rejection_reason: Mapped[str | None] = mapped_column(Text)

    traveler: Mapped[Traveler] = relationship(back_populates="visits")
    moderation_events: Mapped[list[ModerationEvent]] = relationship(
        back_populates="visit", order_by="ModerationEvent.created_at"
    )


class ModerationEvent(Base):
    __tablename__ = "moderation_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    visit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("visits.id"), index=True)
    previous_status: Mapped[ModerationStatus | None] = mapped_column(
        Enum(
            ModerationStatus,
            name="moderation_status",
            values_callable=lambda e: [x.value for x in e],
        )
    )
    new_status: Mapped[ModerationStatus] = mapped_column(
        Enum(
            ModerationStatus,
            name="moderation_status",
            values_callable=lambda e: [x.value for x in e],
        ),
        index=True,
    )
    moderator_admin_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("admins.id"), index=True
    )
    performed_by_root: Mapped[bool] = mapped_column(default=False)
    internal_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )

    visit: Mapped[Visit] = relationship(back_populates="moderation_events")
    moderator: Mapped[Admin | None] = relationship()
