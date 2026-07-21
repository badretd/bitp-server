from __future__ import annotations

import hashlib
import json
import re
import secrets
import uuid
from pathlib import PurePath
from typing import Annotated, cast

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.dependencies import get_db_session, get_settings_from_request
from app.models import ModerationStatus, Traveler, Visit, utc_now
from app.services.screenshots import (
    SanitizedScreenshot,
    ScreenshotError,
    delete_screenshot,
    sanitize_screenshot,
    store_screenshot,
)

router = APIRouter(prefix="/submissions", tags=["client submissions"])
SAFE_TEXT = re.compile(r"^[^\x00-\x08\x0b\x0c\x0e-\x1f\x7f]*$")


class SubmissionResponse(BaseModel):
    id: uuid.UUID
    client_submission_id: uuid.UUID
    traveler_id: uuid.UUID
    status: ModerationStatus
    message: str = "Submission received and queued for moderation"


def _normalize(value: str, field: str, minimum: int, maximum: int) -> str:
    normalized = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not minimum <= len(normalized) <= maximum or not SAFE_TEXT.fullmatch(normalized):
        raise ValueError(f"{field} must contain {minimum}-{maximum} safe characters")
    return normalized


def _fingerprint(
    traveler_id: uuid.UUID,
    location: str,
    note: str,
    client_version: str,
    platform: str,
    screenshot_sha256: str | None,
) -> str:
    canonical = json.dumps(
        [str(traveler_id), location, note, client_version, platform, screenshot_sha256],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _safe_original_filename(upload: UploadFile | None) -> str | None:
    if upload is None or not upload.filename:
        return None
    # Metadata only: never use this value to construct a storage path.
    name = PurePath(upload.filename.replace("\\", "/")).name
    clean = "".join(
        character for character in name if character.isprintable() and character != "\x00"
    )
    return clean[:255] or None


def _response(visit: Visit, status_code: int) -> JSONResponse:
    body = SubmissionResponse(
        id=visit.id,
        client_submission_id=visit.client_submission_id,
        traveler_id=visit.traveler_id,
        status=visit.moderation_status,
    )
    return JSONResponse(status_code=status_code, content=json.loads(body.model_dump_json()))


async def _existing(session: AsyncSession, submission_id: uuid.UUID) -> Visit | None:
    return cast(
        Visit | None,
        await session.scalar(select(Visit).where(Visit.client_submission_id == submission_id)),
    )


async def _touch_traveler(session: AsyncSession, traveler_id: uuid.UUID) -> None:
    """Create the traveler or atomically account for another visit."""
    now = utc_now()
    values = {
        "id": traveler_id,
        "public_slug": secrets.token_urlsafe(12),
        "created_at": now,
        "last_seen_at": now,
        "visit_count": 1,
    }
    bind = session.get_bind()
    if bind.dialect.name == "postgresql":
        statement = postgresql_insert(Traveler).values(**values)
        statement = statement.on_conflict_do_update(
            index_elements=[Traveler.id],
            set_={"last_seen_at": now, "visit_count": Traveler.visit_count + 1},
        )
        await session.execute(statement)
    elif bind.dialect.name == "sqlite":
        sqlite_statement = sqlite_insert(Traveler).values(**values)
        sqlite_statement = sqlite_statement.on_conflict_do_update(
            index_elements=[Traveler.id],
            set_={"last_seen_at": now, "visit_count": Traveler.visit_count + 1},
        )
        await session.execute(sqlite_statement)
    else:  # Application configuration permits PostgreSQL; SQLite is used by isolated tests.
        raise RuntimeError("Unsupported database dialect")


@router.post(
    "",
    response_model=SubmissionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a journey visit",
    description="Accept a text visit and an optional PNG, JPEG, or WebP screenshot.",
    responses={
        200: {"description": "An identical submission was already received"},
        409: {"description": "The submission ID was reused with different content"},
        413: {"description": "The request or screenshot exceeded its configured size limit"},
        429: {"description": "The peer exceeded the submission rate limit"},
        422: {"description": "Invalid fields or screenshot"},
        500: {"description": "A safe internal or storage error response"},
    },
)
async def create_submission(
    client_submission_id: Annotated[
        uuid.UUID, Form(description="Client-generated idempotency key")
    ],
    traveler_id: Annotated[uuid.UUID, Form(description="Stable traveler identifier")],
    location: Annotated[str, Form(min_length=2, max_length=100)],
    note: Annotated[str, Form(min_length=1, max_length=500)],
    client_version: Annotated[str, Form(min_length=1, max_length=50)],
    platform: Annotated[str, Form(min_length=1, max_length=50)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings_from_request)],
    screenshot: Annotated[
        UploadFile | None, File(description="Optional PNG, JPEG, or WebP image")
    ] = None,
) -> JSONResponse:
    try:
        location = _normalize(location, "location", 2, 100)
        note = _normalize(note, "note", 1, 500)
        client_version = _normalize(client_version, "client_version", 1, 50)
        platform = _normalize(platform, "platform", 1, 50)
    except ValueError as exc:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": str(exc),
                    "details": {},
                }
            },
        )

    sanitized: SanitizedScreenshot | None = None
    original_filename = _safe_original_filename(screenshot)
    if screenshot is not None:
        maximum = settings.MAX_SCREENSHOT_SIZE_MB * 1024 * 1024
        raw = await screenshot.read(maximum + 1)
        await screenshot.close()
        try:
            sanitized = sanitize_screenshot(raw, maximum)
        except ScreenshotError as exc:
            return JSONResponse(
                status_code=413 if exc.code == "SCREENSHOT_TOO_LARGE" else 422,
                content={"error": {"code": exc.code, "message": exc.message, "details": {}}},
            )

    fingerprint = _fingerprint(
        traveler_id,
        location,
        note,
        client_version,
        platform,
        sanitized.sha256 if sanitized else None,
    )
    existing = await _existing(session, client_submission_id)
    if existing is not None:
        if existing.submission_fingerprint != fingerprint:
            return JSONResponse(
                status_code=409,
                content={
                    "error": {
                        "code": "DUPLICATE_SUBMISSION_CONFLICT",
                        "message": "The submission ID is already used by different content",
                        "details": {},
                    }
                },
            )
        return _response(existing, 200)

    await _touch_traveler(session, traveler_id)

    visit = Visit(
        client_submission_id=client_submission_id,
        traveler_id=traveler_id,
        location=location,
        note=note,
        client_version=client_version,
        platform=platform,
        moderation_status=ModerationStatus.PENDING,
        public_slug=secrets.token_urlsafe(12),
        submission_fingerprint=fingerprint,
        screenshot_original_filename=original_filename if sanitized else None,
        screenshot_content_type=sanitized.content_type if sanitized else None,
        screenshot_size_bytes=len(sanitized.data) if sanitized else None,
        screenshot_sha256=sanitized.sha256 if sanitized else None,
    )
    session.add(visit)
    storage_key: str | None = None
    try:
        await session.flush()
        if sanitized is not None:
            storage_key = store_screenshot(
                settings.LOCAL_STORAGE_PATH, traveler_id, visit.id, sanitized.data
            )
            visit.screenshot_storage_key = storage_key
        await session.commit()
    except IntegrityError:
        await session.rollback()
        delete_screenshot(settings.LOCAL_STORAGE_PATH, storage_key)
        concurrent = await _existing(session, client_submission_id)
        if concurrent is not None and concurrent.submission_fingerprint == fingerprint:
            return _response(concurrent, 200)
        if concurrent is not None:
            return JSONResponse(
                status_code=409,
                content={
                    "error": {
                        "code": "DUPLICATE_SUBMISSION_CONFLICT",
                        "message": "The submission ID is already used by different content",
                        "details": {},
                    }
                },
            )
        raise
    except OSError:
        await session.rollback()
        delete_screenshot(settings.LOCAL_STORAGE_PATH, storage_key)
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "STORAGE_ERROR",
                    "message": "The screenshot could not be stored",
                    "details": {},
                }
            },
        )
    return _response(visit, 201)
