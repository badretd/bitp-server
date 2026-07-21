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
from app.models import Admin, AdminInvitation, AdminRole, AdminSession, AuditLog
from app.services.authentication import create_session, hash_password


def csrf_from(html: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert match
    return match.group(1)


def test_root_and_manager_administrator_management_workflows() -> None:
    async def exercise() -> None:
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
        async with factory() as session:
            manager = Admin(
                email="manager@example.test",
                display_name="Manager",
                password_hash=hash_password("strong-manager-password"),
                role=AdminRole.ADMIN_MANAGER,
                is_active=True,
                created_by_root=True,
            )
            moderator = Admin(
                email="moderator@example.test",
                display_name="Moderator",
                password_hash=hash_password("strong-moderator-password"),
                role=AdminRole.MODERATOR,
                is_active=True,
                created_by_root=True,
            )
            other_manager = Admin(
                email="manager2@example.test",
                display_name="Other Manager",
                password_hash=hash_password("strong-manager-password-2"),
                role=AdminRole.ADMIN_MANAGER,
                is_active=True,
                created_by_root=True,
            )
            session.add_all([manager, moderator, other_manager])
            await session.flush()
            manager_id, moderator_id, other_manager_id = (
                manager.id,
                moderator.id,
                other_manager.id,
            )
            await session.commit()

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test", follow_redirects=False
        ) as client:
            login = await client.get("/admin/login")
            logged_in = await client.post(
                "/admin/login",
                data={
                    "email": "manager@example.test",
                    "password": "strong-manager-password",
                    "csrf_token": csrf_from(login.text),
                },
            )
            assert logged_in.status_code == 303
            page = await client.get("/admin/admins")
            assert page.status_code == 200
            assert "moderator@example.test" in page.text
            csrf = csrf_from(page.text)

            promoted = await client.post(
                f"/admin/admins/{moderator_id}/role",
                data={"role": "admin_manager", "csrf_token": csrf},
            )
            assert promoted.status_code == 403
            self_disabled = await client.post(
                f"/admin/admins/{manager_id}/active",
                data={"active": "false", "csrf_token": csrf},
            )
            assert self_disabled.status_code == 403
            peer_disabled = await client.post(
                f"/admin/admins/{other_manager_id}/active",
                data={"active": "false", "csrf_token": csrf},
            )
            assert peer_disabled.status_code == 403

            changed = await client.post(
                f"/admin/admins/{moderator_id}/role",
                data={"role": "viewer", "csrf_token": csrf},
            )
            assert changed.status_code == 303
            invite = await client.get("/admin/invitations/new")
            created = await client.post(
                "/admin/invitations/new",
                data={
                    "email": "viewer@example.test",
                    "role": "viewer",
                    "expiration_hours": "2",
                    "csrf_token": csrf_from(invite.text),
                },
            )
            assert created.status_code == 200
            listing = await client.get("/admin/admins")
            async with factory() as session:
                invitation = await session.scalar(select(AdminInvitation))
                assert invitation is not None
                invitation_id = invitation.id
            revoked = await client.post(
                f"/admin/invitations/{invitation_id}/revoke",
                data={"csrf_token": csrf_from(listing.text)},
            )
            assert revoked.status_code == 303

        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test", follow_redirects=False
        ) as root_client:
            root_login = await root_client.get("/admin/root-login")
            await root_client.post(
                "/admin/root-login",
                data={
                    "root_secret": get_settings().ROOT_ADMIN_SECRET.get_secret_value(),
                    "csrf_token": csrf_from(root_login.text),
                },
            )
            page = await root_client.get("/admin/admins")
            csrf = csrf_from(page.text)
            promoted = await root_client.post(
                f"/admin/admins/{moderator_id}/role",
                data={"role": "admin_manager", "csrf_token": csrf},
            )
            assert promoted.status_code == 303
            async with factory() as session:
                # Create an additional live session which the root action must revoke.
                request = type("RequestStub", (), {"client": None, "headers": {}})()
                await create_session(
                    session,
                    request,
                    get_settings(),
                    admin_id=moderator_id,  # type: ignore[arg-type]
                )
                await session.commit()
            page = await root_client.get("/admin/admins")
            revoked = await root_client.post(
                f"/admin/admins/{moderator_id}/sessions/revoke",
                data={"csrf_token": csrf_from(page.text)},
            )
            assert revoked.status_code == 303

        async with factory() as session:
            moderator = await session.get(Admin, moderator_id)
            invitation = await session.scalar(select(AdminInvitation))
            assert moderator and moderator.role is AdminRole.ADMIN_MANAGER
            assert invitation and invitation.revoked_at is not None
            assert (
                await session.scalar(
                    select(func.count(AdminSession.id)).where(
                        AdminSession.admin_id == moderator_id,
                        AdminSession.revoked_at.is_not(None),
                    )
                )
                == 1
            )
            actions = set((await session.scalars(select(AuditLog.action))).all())
            assert "admin.role_changed" in actions
            assert "admin.sessions_revoked" in actions
            assert "invitation.revoked" in actions
        await engine.dispose()

    asyncio.run(exercise())
