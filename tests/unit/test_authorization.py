import uuid

from app.models import AdminRole
from app.services.authentication import Principal
from app.services.authorization import (
    Permission,
    can_assign_role,
    can_invite_role,
    can_manage_admin,
    has_permission,
)


def principal(role: AdminRole) -> Principal:
    return Principal(is_root=False, session_id=uuid.uuid4(), role=role)


def test_role_permissions_and_invitation_boundaries() -> None:
    root = Principal(is_root=True, session_id=uuid.uuid4())
    manager = principal(AdminRole.ADMIN_MANAGER)
    moderator = principal(AdminRole.MODERATOR)
    viewer = principal(AdminRole.VIEWER)

    assert has_permission(root, Permission.MANAGE_ADMINS)
    assert has_permission(manager, Permission.MODERATE_SUBMISSION)
    assert has_permission(moderator, Permission.MODERATE_SUBMISSION)
    assert not has_permission(moderator, Permission.MANAGE_ADMINS)
    assert not has_permission(viewer, Permission.MODERATE_SUBMISSION)
    assert can_invite_role(root, AdminRole.ADMIN_MANAGER)
    assert can_invite_role(manager, AdminRole.MODERATOR)
    assert can_invite_role(manager, AdminRole.VIEWER)
    assert not can_invite_role(manager, AdminRole.ADMIN_MANAGER)
    assert not can_invite_role(moderator, AdminRole.VIEWER)


def test_administrator_management_boundaries() -> None:
    admin_id = uuid.uuid4()
    root = Principal(is_root=True, session_id=uuid.uuid4())
    manager = Principal(
        is_root=False,
        session_id=uuid.uuid4(),
        admin_id=admin_id,
        role=AdminRole.ADMIN_MANAGER,
    )
    moderator_id = uuid.uuid4()

    assert can_manage_admin(root, admin_id, AdminRole.ADMIN_MANAGER)
    assert not can_manage_admin(manager, admin_id, AdminRole.ADMIN_MANAGER)
    assert not can_manage_admin(manager, uuid.uuid4(), AdminRole.ADMIN_MANAGER)
    assert can_manage_admin(manager, moderator_id, AdminRole.MODERATOR)
    assert can_manage_admin(manager, moderator_id, AdminRole.VIEWER)
    assert can_assign_role(root, moderator_id, AdminRole.ADMIN_MANAGER)
    assert not can_assign_role(manager, moderator_id, AdminRole.ADMIN_MANAGER)
    assert can_assign_role(manager, moderator_id, AdminRole.VIEWER)
