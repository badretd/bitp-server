import os

import pytest
from sqlalchemy import text

from app.database import create_engine


@pytest.mark.skipif(not os.getenv("RUN_POSTGRES_TESTS"), reason="requires PostgreSQL")
async def test_postgres_accepts_connections() -> None:
    engine = create_engine(os.environ["DATABASE_URL"])
    try:
        async with engine.connect() as connection:
            assert await connection.scalar(text("SELECT 1")) == 1
    finally:
        await engine.dispose()
