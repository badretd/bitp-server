from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, Enum, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)  # noqa: UP017 -- runtime also supports Python 3.10


class ModerationStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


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
