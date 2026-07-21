import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from pathlib import Path

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import Base, create_engine, create_session_factory
from app.dependencies import get_db_session
from app.main import create_app
from app.models import ModerationStatus, Traveler, Visit


def test_public_pages_and_api_publish_only_approved_visits(tmp_path: Path) -> None:
    async def exercise() -> None:
        engine = create_engine("sqlite+aiosqlite:///:memory:")
        factory = create_session_factory(engine)
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

        traveler_id = uuid.uuid4()
        approved_slug = "approved-visit"
        pending_slug = "pending-visit"
        screenshot_key = f"visits/{traveler_id}/{uuid.uuid4()}/screenshot.webp"
        screenshot_path = tmp_path / screenshot_key
        screenshot_path.parent.mkdir(parents=True)
        screenshot_path.write_bytes(b"safe-webp-placeholder")
        now = datetime.now(timezone.utc)  # noqa: UP017 -- test runner may be Python 3.10
        async with factory() as session:
            traveler = Traveler(
                id=traveler_id,
                public_slug="traveler-public",
                created_at=now,
                last_seen_at=now,
                visit_count=2,
            )
            session.add(traveler)
            session.add_all(
                [
                    Visit(
                        id=uuid.uuid4(),
                        client_submission_id=uuid.uuid4(),
                        traveler_id=traveler_id,
                        location="Yekaterinburg",
                        note="<script>alert('escaped')</script>\nA public note",
                        screenshot_storage_key=screenshot_key,
                        submission_fingerprint="a" * 64,
                        client_version="1.0",
                        platform="test",
                        moderation_status=ModerationStatus.APPROVED,
                        public_slug=approved_slug,
                        created_at=now,
                        approved_at=now,
                    ),
                    Visit(
                        id=uuid.uuid4(),
                        client_submission_id=uuid.uuid4(),
                        traveler_id=traveler_id,
                        location="Private place",
                        note="This must stay private",
                        submission_fingerprint="b" * 64,
                        client_version="1.0",
                        platform="test",
                        moderation_status=ModerationStatus.PENDING,
                        public_slug=pending_slug,
                        created_at=now,
                    ),
                ]
            )
            await session.commit()

        async def database_override() -> AsyncIterator[AsyncSession]:
            async with factory() as session:
                yield session

        app = create_app()
        app.state.settings = get_settings().model_copy(update={"LOCAL_STORAGE_PATH": tmp_path})
        app.dependency_overrides[get_db_session] = database_override
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            home = await client.get("/")
            assert home.status_code == 200
            assert "Yekaterinburg" in home.text
            assert "Private place" not in home.text
            assert "Client coming soon" in home.text

            journey = await client.get("/journey")
            assert journey.status_code == 200
            assert "&lt;script&gt;" in journey.text
            assert "<script>" not in journey.text

            approved = await client.get(f"/journey/{approved_slug}")
            pending = await client.get(f"/journey/{pending_slug}")
            assert approved.status_code == 200
            assert pending.status_code == 404

            image = await client.get(f"/journey/{approved_slug}/screenshot")
            assert image.status_code == 200
            assert image.headers["content-type"] == "image/webp"
            assert image.headers["x-content-type-options"] == "nosniff"

            stats = await client.get("/api/v1/public/stats")
            assert stats.json()["approved_visit_count"] == 1
            assert stats.json()["known_traveler_count"] == 1
            visits = await client.get("/api/v1/public/visits")
            assert visits.json()["total"] == 1
            assert "id" not in visits.json()["items"][0]
            private_api = await client.get(f"/api/v1/public/visits/{pending_slug}")
            assert private_api.status_code == 404

        await engine.dispose()

    asyncio.run(exercise())


def test_empty_homepage_renders(tmp_path: Path) -> None:
    async def exercise() -> None:
        engine = create_engine("sqlite+aiosqlite:///:memory:")
        factory = create_session_factory(engine)
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

        async def database_override() -> AsyncIterator[AsyncSession]:
            async with factory() as session:
                yield session

        app = create_app()
        app.state.settings = get_settings().model_copy(update={"LOCAL_STORAGE_PATH": tmp_path})
        app.dependency_overrides[get_db_session] = database_override
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/")
            assert response.status_code == 200
            assert "listening for the first approved signal" in response.text
        await engine.dispose()

    asyncio.run(exercise())
