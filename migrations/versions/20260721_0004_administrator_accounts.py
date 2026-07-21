"""Add administrator accounts and invitations.

Revision ID: 20260721_0004
Revises: 20260721_0003
Create Date: 2026-07-21
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260721_0004"
down_revision: str | None = "20260721_0003"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    role = postgresql.ENUM(
        "admin_manager", "moderator", "viewer", name="admin_role", create_type=False
    )
    postgresql.ENUM("admin_manager", "moderator", "viewer", name="admin_role").create(
        op.get_bind(), checkfirst=True
    )
    op.create_table(
        "admins",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("password_hash", sa.String(512), nullable=False),
        sa.Column("role", role, nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invited_by_admin_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_root", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["invited_by_admin_id"], ["admins.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )
    for column in ("email", "invited_by_admin_id", "is_active", "role"):
        op.create_index(op.f(f"ix_admins_{column}"), "admins", [column])
    op.create_table(
        "admin_invitations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=True),
        sa.Column("role", role, nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("invited_by_admin_id", sa.Uuid(), nullable=True),
        sa.Column("invited_by_root", sa.Boolean(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["invited_by_admin_id"], ["admins.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    for column in ("email", "expires_at", "invited_by_admin_id", "role", "token_hash"):
        op.create_index(op.f(f"ix_admin_invitations_{column}"), "admin_invitations", [column])
    op.create_foreign_key(
        op.f("fk_admin_sessions_admin_id_admins"),
        "admin_sessions",
        "admins",
        ["admin_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_admin_sessions_admin_id_admins"), "admin_sessions", type_="foreignkey"
    )
    op.drop_table("admin_invitations")
    op.drop_table("admins")
    sa.Enum(name="admin_role").drop(op.get_bind(), checkfirst=True)
