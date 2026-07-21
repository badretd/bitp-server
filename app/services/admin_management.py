from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Admin, AdminRole, AdminSession, utc_now
from app.services.authentication import Principal
from app.services.authorization import can_assign_role, can_manage_admin


class AdminManagementError(ValueError):
    pass


@dataclass(frozen=True)
class AdminChange:
    admin: Admin
    changed: bool
    sessions_revoked: int = 0


async def get_manageable_admin(
    session: AsyncSession, principal: Principal, admin_id: uuid.UUID
) -> Admin:
    admin = await session.get(Admin, admin_id)
    if admin is None:
        raise LookupError("administrator not found")
    if not can_manage_admin(principal, admin.id, admin.role):
        raise PermissionError("administrator cannot be managed")
    return admin


async def change_role(
    session: AsyncSession, principal: Principal, admin_id: uuid.UUID, role: AdminRole
) -> AdminChange:
    admin = await get_manageable_admin(session, principal, admin_id)
    if not can_assign_role(principal, admin.id, role):
        raise PermissionError("role cannot be assigned")
    if admin.role is role:
        return AdminChange(admin, False)
    admin.role = role
    return AdminChange(admin, True)


async def set_active(
    session: AsyncSession,
    principal: Principal,
    admin_id: uuid.UUID,
    *,
    active: bool,
    confirm_last_manager: bool = False,
) -> AdminChange:
    admin = await get_manageable_admin(session, principal, admin_id)
    if admin.is_active is active:
        return AdminChange(admin, False)
    if not active and admin.role is AdminRole.ADMIN_MANAGER:
        active_managers = await session.scalar(
            select(func.count(Admin.id)).where(
                Admin.role == AdminRole.ADMIN_MANAGER, Admin.is_active.is_(True)
            )
        )
        if (active_managers or 0) <= 1 and not confirm_last_manager:
            raise AdminManagementError("Explicit confirmation is required for the final manager")
    admin.is_active = active
    revoked = await revoke_sessions(session, principal, admin_id) if not active else 0
    return AdminChange(admin, True, revoked)


async def revoke_sessions(session: AsyncSession, principal: Principal, admin_id: uuid.UUID) -> int:
    await get_manageable_admin(session, principal, admin_id)
    result = await session.execute(
        update(AdminSession)
        .where(AdminSession.admin_id == admin_id, AdminSession.revoked_at.is_(None))
        .values(revoked_at=utc_now())
    )
    return result.rowcount  # type: ignore[attr-defined, no-any-return]
