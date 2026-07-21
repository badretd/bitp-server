import asyncio
import re
from collections.abc import AsyncIterator

from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import Base, create_engine, create_session_factory
from app.dependencies import get_db_session
from app.main import create_app
from app.models import Admin, AdminInvitation, AdminRole
from app.services.authentication import SESSION_COOKIE


def csrf_from(html: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert match
    return match.group(1)


async def auth_app():  # type: ignore[no-untyped-def]
    engine = create_engine("sqlite+aiosqlite:///:memory:")
    factory = create_session_factory(engine)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async def database_override() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app = create_app()
    app.state.settings = get_settings()
    app.dependency_overrides[get_db_session] = database_override
    return app, engine, factory


def test_root_invitation_acceptance_and_admin_login() -> None:
    async def exercise() -> None:
        app, engine, factory = await auth_app()
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test", follow_redirects=False
        ) as client:
            form = await client.get("/admin/root-login")
            await client.post(
                "/admin/root-login",
                data={
                    "root_secret": get_settings().ROOT_ADMIN_SECRET.get_secret_value(),
                    "csrf_token": csrf_from(form.text),
                },
            )
            invite_form = await client.get("/admin/invitations/new")
            created = await client.post(
                "/admin/invitations/new",
                data={
                    "email": "moderator@example.test",
                    "display_name": "Demo Moderator",
                    "role": "moderator",
                    "csrf_token": csrf_from(invite_form.text),
                },
            )
            assert created.status_code == 200
            match = re.search(
                r'value="(http://localhost:8000/admin/invitations/([^"]+))"', created.text
            )
            assert match
            token = match.group(2)
            async with factory() as session:
                invitation = await session.scalar(select(AdminInvitation))
                assert invitation and invitation.token_hash != token

            client.cookies.clear()
            acceptance = await client.get(f"/admin/invitations/{token}")
            accepted = await client.post(
                f"/admin/invitations/{token}",
                data={
                    "display_name": "Demo Moderator",
                    "password": "a-strong-password-123",
                    "password_confirmation": "a-strong-password-123",
                    "csrf_token": csrf_from(acceptance.text),
                },
            )
            assert accepted.status_code == 303
            assert client.cookies.get(SESSION_COOKIE)
            assert (await client.get("/admin")).status_code == 200
            assert (await client.get(f"/admin/invitations/{token}")).status_code == 404

            client.cookies.clear()
            login_form = await client.get("/admin/login")
            logged_in = await client.post(
                "/admin/login",
                data={
                    "email": "MODERATOR@example.test",
                    "password": "a-strong-password-123",
                    "csrf_token": csrf_from(login_form.text),
                },
            )
            assert logged_in.status_code == 303

        async with factory() as session:
            admin = await session.scalar(select(Admin))
            assert admin and admin.role is AdminRole.MODERATOR
            assert admin.password_hash != "a-strong-password-123"
            admin.is_active = False
            await session.commit()
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            form = await client.get("/admin/login")
            denied = await client.post(
                "/admin/login",
                data={
                    "email": "moderator@example.test",
                    "password": "a-strong-password-123",
                    "csrf_token": csrf_from(form.text),
                },
            )
            assert denied.status_code == 401
        await engine.dispose()

    asyncio.run(exercise())
