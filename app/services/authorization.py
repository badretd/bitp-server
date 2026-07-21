from __future__ import annotations

import enum

from app.models import AdminRole
from app.services.authentication import Principal


class Permission(str, enum.Enum):
    VIEW_ADMIN = "view_admin"
    MODERATE_SUBMISSION = "moderate_submission"
    MANAGE_ADMINS = "manage_admins"
    INVITE_ADMIN = "invite_admin"
    VIEW_AUDIT = "view_audit"


ROLE_PERMISSIONS: dict[AdminRole, frozenset[Permission]] = {
    AdminRole.ADMIN_MANAGER: frozenset(Permission),
    AdminRole.MODERATOR: frozenset({Permission.VIEW_ADMIN, Permission.MODERATE_SUBMISSION}),
    AdminRole.VIEWER: frozenset({Permission.VIEW_ADMIN}),
}


def has_permission(principal: Principal, permission: Permission) -> bool:
    return principal.is_root or (
        principal.role is not None and permission in ROLE_PERMISSIONS[principal.role]
    )


def can_invite_role(principal: Principal, role: AdminRole) -> bool:
    if principal.is_root:
        return True
    return principal.role is AdminRole.ADMIN_MANAGER and role in {
        AdminRole.MODERATOR,
        AdminRole.VIEWER,
    }
