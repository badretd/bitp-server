import asyncio
import re
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import Base, create_engine, create_session_factory
from app.dependencies import get_db_session
from app.main import create_app
from app.models import (
    Admin,
    AdminRole,
    AdminSession,
    AuditLog,
    ModerationEvent,
    ModerationStatus,
    Traveler,
    Visit,
)
from app.services.authentication import SESSION_COOKIE, hash_password, keyed_hash


def csrf_from(html: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert match
    return match.group(1)


def test_moderation_dashboard_queue_and_decisions(tmp_path: Path) -> None:
    async def exercise() -> None:
        engine = create_engine("sqlite+aiosqlite:///:memory:")
        factory = create_session_factory(engine)
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        now = datetime.now(timezone.utc)  # noqa: UP017
        traveler_id = uuid.uuid4()
        pending_id = uuid.uuid4()
        moderator_id = uuid.uuid4()
        viewer_id = uuid.uuid4()
        moderator_token = "moderator-session"
        viewer_token = "viewer-session"
        settings = get_settings().model_copy(update={"LOCAL_STORAGE_PATH": tmp_path})
        async with factory() as session:
            session.add(
                Traveler(
                    id=traveler_id,
                    public_slug="test-traveler",
                    visit_count=2,
                    created_at=now,
                )
            )
            session.add_all(
                [
                    Admin(
                        id=moderator_id,
                        email="moderator@example.test",
                        display_name="Moderator",
                        password_hash=hash_password("strong-password"),
                        role=AdminRole.MODERATOR,
                        is_active=True,
                    ),
                    Admin(
                        id=viewer_id,
                        email="viewer@example.test",
                        display_name="Viewer",
                        password_hash=hash_password("strong-password"),
                        role=AdminRole.VIEWER,
                        is_active=True,
                    ),
                    Visit(
                        id=pending_id,
                        client_submission_id=uuid.uuid4(),
                        traveler_id=traveler_id,
                        location="Yekaterinburg",
                        note="Please review this visit",
                        submission_fingerprint="a" * 64,
                        client_version="1.2.3",
                        platform="linux",
                        moderation_status=ModerationStatus.PENDING,
                        public_slug="pending-test",
                        created_at=now,
                    ),
                    Visit(
                        client_submission_id=uuid.uuid4(),
                        traveler_id=traveler_id,
                        location="Other city",
                        note="Already approved",
                        submission_fingerprint="b" * 64,
                        client_version="1.2.3",
                        platform="windows",
                        moderation_status=ModerationStatus.APPROVED,
                        public_slug="approved-test",
                        created_at=now,
                        approved_at=now,
                    ),
                    AdminSession(
                        token_hash=keyed_hash(moderator_token, settings),
                        admin_id=moderator_id,
                        is_root=False,
                        created_at=now,
                        last_seen_at=now,
                        expires_at=now + timedelta(hours=1),
                    ),
                    AdminSession(
                        token_hash=keyed_hash(viewer_token, settings),
                        admin_id=viewer_id,
                        is_root=False,
                        created_at=now,
                        last_seen_at=now,
                        expires_at=now + timedelta(hours=1),
                    ),
                ]
            )
            await session.commit()

        async def database_override() -> AsyncIterator[AsyncSession]:
            async with factory() as session:
                yield session

        app = create_app()
        app.state.settings = settings
        app.dependency_overrides[get_db_session] = database_override
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test", follow_redirects=False
        ) as client:
            anonymous = await client.get("/admin/moderation")
            assert anonymous.status_code == 303

            client.cookies.set(SESSION_COOKIE, viewer_token)
            dashboard = await client.get("/admin")
            assert dashboard.status_code == 200
            assert "Failed logins today" not in dashboard.text
            assert "Yekaterinburg" in (await client.get("/admin/moderation")).text
            denied = await client.post(
                f"/admin/submissions/{pending_id}/moderate",
                data={"decision": "approved", "csrf_token": csrf_from(dashboard.text)},
            )
            assert denied.status_code == 403

            client.cookies.clear()
            client.cookies.set(SESSION_COOKIE, moderator_token)
            detail = await client.get(f"/admin/submissions/{pending_id}")
            assert detail.status_code == 200
            csrf = csrf_from(detail.text)
            missing_reason = await client.post(
                f"/admin/submissions/{pending_id}/moderate",
                data={"decision": "rejected", "csrf_token": csrf},
            )
            assert missing_reason.status_code == 422
            approved = await client.post(
                f"/admin/submissions/{pending_id}/moderate",
                headers={"HX-Request": "true"},
                data={
                    "decision": "approved",
                    "internal_note": "Looks authentic",
                    "csrf_token": csrf,
                },
            )
            assert approved.status_code == 200
            assert "Decision saved" in approved.text
            duplicate = await client.post(
                f"/admin/submissions/{pending_id}/moderate",
                headers={"HX-Request": "true"},
                data={"decision": "approved", "csrf_token": csrf},
            )
            assert "no duplicate event" in duplicate.text
            rejected = await client.post(
                f"/admin/submissions/{pending_id}/moderate",
                data={
                    "decision": "rejected",
                    "rejection_reason": "Location cannot be verified",
                    "csrf_token": csrf,
                },
            )
            assert rejected.status_code == 303
            history = await client.get(f"/admin/submissions/{pending_id}")
            assert "Looks authentic" in history.text
            assert "Location cannot be verified" in history.text
            filtered = await client.get("/admin/moderation?status=rejected&platform=linux")
            assert "Yekaterinburg" in filtered.text
            assert "Other city" not in filtered.text

        async with factory() as session:
            visit = await session.get(Visit, pending_id)
            assert visit and visit.moderation_status is ModerationStatus.REJECTED
            assert visit.approved_at is None
            assert visit.rejected_at is not None
            assert await session.scalar(select(func.count(ModerationEvent.id))) == 2
            assert (
                await session.scalar(
                    select(func.count(AuditLog.id)).where(AuditLog.target_id == pending_id)
                )
                == 2
            )
        await engine.dispose()

    asyncio.run(exercise())
