import asyncio
import io
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

from httpx import ASGITransport, AsyncClient
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import Base, create_engine, create_session_factory
from app.dependencies import get_db_session
from app.main import create_app


def test_submission_creation_retry_and_conflict(tmp_path: Path) -> None:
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
        submission_id = uuid.uuid4()
        traveler_id = uuid.uuid4()
        fields = {
            "client_submission_id": str(submission_id),
            "traveler_id": str(traveler_id),
            "location": "  Yekaterinburg  ",
            "note": "First line\r\nSecond line",
            "client_version": "1.0.0",
            "platform": "windows",
        }
        image_data = io.BytesIO()
        Image.new("RGB", (12, 10), "navy").save(image_data, format="PNG")
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            created = await client.post(
                "/api/v1/submissions",
                data=fields,
                files={"screenshot": ("../unsafe.png", image_data.getvalue(), "text/html")},
            )
            assert created.status_code == 201
            assert created.json()["status"] == "pending"

            retry = await client.post(
                "/api/v1/submissions",
                data=fields,
                files={"screenshot": ("other-name.png", image_data.getvalue(), "image/png")},
            )
            assert retry.status_code == 200
            assert retry.json() == created.json()

            conflict = await client.post("/api/v1/submissions", data={**fields, "note": "Changed"})
            assert conflict.status_code == 409
            assert conflict.json()["error"]["code"] == "DUPLICATE_SUBMISSION_CONFLICT"

        stored = list(tmp_path.glob("visits/*/*/screenshot.webp"))
        assert len(stored) == 1
        with Image.open(stored[0]) as image:
            assert image.format == "WEBP"
        await engine.dispose()

    asyncio.run(exercise())
