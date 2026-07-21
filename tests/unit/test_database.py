import asyncio

from sqlalchemy import text

from app.database import create_engine, create_session_factory


def test_async_session_executes_query_with_isolated_sqlite() -> None:
    async def exercise_session() -> None:
        engine = create_engine("sqlite+aiosqlite:///:memory:")
        factory = create_session_factory(engine)
        try:
            async with factory() as session:
                assert await session.scalar(text("SELECT 1")) == 1
        finally:
            await engine.dispose()

    asyncio.run(exercise_session())
