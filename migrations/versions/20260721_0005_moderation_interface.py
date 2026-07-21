"""Add immutable moderation history.

Revision ID: 20260721_0005
Revises: 20260721_0004
Create Date: 2026-07-21
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260721_0005"
down_revision: str | None = "20260721_0004"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    status = postgresql.ENUM(
        "pending", "approved", "rejected", name="moderation_status", create_type=False
    )
    op.create_table(
        "moderation_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("visit_id", sa.Uuid(), nullable=False),
        sa.Column("previous_status", status, nullable=True),
        sa.Column("new_status", status, nullable=False),
        sa.Column("moderator_admin_id", sa.Uuid(), nullable=True),
        sa.Column("performed_by_root", sa.Boolean(), nullable=False),
        sa.Column("internal_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["moderator_admin_id"], ["admins.id"]),
        sa.ForeignKeyConstraint(["visit_id"], ["visits.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("created_at", "moderator_admin_id", "new_status", "visit_id"):
        op.create_index(op.f(f"ix_moderation_events_{column}"), "moderation_events", [column])


def downgrade() -> None:
    op.drop_table("moderation_events")
