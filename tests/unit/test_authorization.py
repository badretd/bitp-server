import uuid

from app.models import AdminRole
from app.services.authentication import Principal
from app.services.authorization import Permission, can_invite_role, has_permission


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
