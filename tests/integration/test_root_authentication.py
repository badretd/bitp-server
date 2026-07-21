import asyncio
import re
from collections.abc import AsyncIterator

from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import Base, create_engine, create_session_factory
from app.dependencies import get_db_session
from app.main import create_app
from app.models import AdminSession, AuditLog
from app.services.authentication import ROOT_LOGIN_LIMIT, SESSION_COOKIE


def csrf_from(html: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert match
    return match.group(1)


async def auth_app(*, enabled: bool = True):  # type: ignore[no-untyped-def]
    engine = create_engine("sqlite+aiosqlite:///:memory:")
    factory = create_session_factory(engine)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def database_override() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app = create_app()
    app.state.settings = get_settings().model_copy(update={"ROOT_LOGIN_ENABLED": enabled})
    app.dependency_overrides[get_db_session] = database_override
    return app, engine, factory


def test_root_login_creates_opaque_server_session_and_logout_revokes_it() -> None:
    async def exercise() -> None:
        app, engine, factory = await auth_app()
        secret = get_settings().ROOT_ADMIN_SECRET.get_secret_value()
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test", follow_redirects=False
        ) as client:
            form = await client.get("/admin/root-login")
            csrf = csrf_from(form.text)
            logged_in = await client.post(
                "/admin/root-login", data={"root_secret": secret, "csrf_token": csrf}
            )
            assert logged_in.status_code == 303
            assert logged_in.headers["location"] == "/admin"
            assert "httponly" in logged_in.headers["set-cookie"].lower()
            raw_token = client.cookies.get(SESSION_COOKIE)
            assert raw_token and secret not in raw_token

            async with factory() as session:
                stored = await session.scalar(select(AdminSession))
                assert stored is not None and stored.is_root
                assert stored.token_hash != raw_token
                assert len(stored.token_hash) == 64

            protected = await client.get("/admin")
            assert protected.status_code == 200
            assert "authenticated as root" in protected.text
            logout_csrf = csrf_from(protected.text)
            logged_out = await client.post("/admin/logout", data={"csrf_token": logout_csrf})
            assert logged_out.status_code == 303

            client.cookies.set(SESSION_COOKIE, raw_token, path="/admin")
            rejected = await client.get("/admin")
            assert rejected.status_code == 303
            assert rejected.headers["location"] == "/admin/root-login"

        async with factory() as session:
            stored = await session.scalar(select(AdminSession))
            assert stored is not None and stored.revoked_at is not None
            actions = set((await session.scalars(select(AuditLog.action))).all())
            assert {"root.login.succeeded", "root.logout"} <= actions
        await engine.dispose()

    asyncio.run(exercise())


def test_root_login_failure_csrf_disable_and_rate_limit() -> None:
    async def exercise() -> None:
        app, engine, factory = await auth_app()
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test", follow_redirects=False
        ) as client:
            no_csrf = await client.post(
                "/admin/root-login", data={"root_secret": "wrong", "csrf_token": "wrong"}
            )
            assert no_csrf.status_code == 403

            for _ in range(ROOT_LOGIN_LIMIT):
                form = await client.get("/admin/root-login")
                failed = await client.post(
                    "/admin/root-login",
                    data={"root_secret": "wrong", "csrf_token": csrf_from(form.text)},
                )
                assert failed.status_code == 401
                assert "wrong" not in failed.text
                assert get_settings().ROOT_ADMIN_SECRET.get_secret_value() not in failed.text

            form = await client.get("/admin/root-login")
            limited = await client.post(
                "/admin/root-login",
                data={
                    "root_secret": get_settings().ROOT_ADMIN_SECRET.get_secret_value(),
                    "csrf_token": csrf_from(form.text),
                },
            )
            assert limited.status_code == 429

        async with factory() as session:
            assert await session.scalar(select(func.count(AdminSession.id))) == 0
        await engine.dispose()

        disabled_app, disabled_engine, _ = await auth_app(enabled=False)
        async with AsyncClient(
            transport=ASGITransport(app=disabled_app), base_url="http://test"
        ) as client:
            form = await client.get("/admin/root-login")
            response = await client.post(
                "/admin/root-login",
                data={
                    "root_secret": get_settings().ROOT_ADMIN_SECRET.get_secret_value(),
                    "csrf_token": csrf_from(form.text),
                },
            )
            assert response.status_code == 401
        await disabled_engine.dispose()

    asyncio.run(exercise())
