"""Add travelers and visits for client submissions.

Revision ID: 20260721_0002
Revises: 20260721_0001
Create Date: 2026-07-21
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260721_0002"
down_revision: str | None = "20260721_0001"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    moderation_status = postgresql.ENUM(
        "pending", "approved", "rejected", name="moderation_status", create_type=False
    )
    postgresql.ENUM("pending", "approved", "rejected", name="moderation_status").create(
        op.get_bind(), checkfirst=True
    )
    op.create_table(
        "travelers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("public_slug", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("visit_count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_travelers")),
        sa.UniqueConstraint("public_slug", name=op.f("uq_travelers_public_slug")),
    )
    op.create_index(op.f("ix_travelers_public_slug"), "travelers", ["public_slug"])
    op.create_table(
        "visits",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("client_submission_id", sa.Uuid(), nullable=False),
        sa.Column("traveler_id", sa.Uuid(), nullable=False),
        sa.Column("location", sa.String(length=100), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("screenshot_storage_key", sa.String(length=500), nullable=True),
        sa.Column("screenshot_original_filename", sa.String(length=255), nullable=True),
        sa.Column("screenshot_content_type", sa.String(length=50), nullable=True),
        sa.Column("screenshot_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("screenshot_sha256", sa.String(length=64), nullable=True),
        sa.Column("submission_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("client_version", sa.String(length=50), nullable=False),
        sa.Column("platform", sa.String(length=50), nullable=False),
        sa.Column("moderation_status", moderation_status, nullable=False),
        sa.Column("public_slug", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("moderated_by_admin_id", sa.Uuid(), nullable=True),
        sa.Column("moderated_by_root", sa.Boolean(), nullable=False),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["traveler_id"], ["travelers.id"], name=op.f("fk_visits_traveler_id_travelers")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_visits")),
        sa.UniqueConstraint("client_submission_id", name=op.f("uq_visits_client_submission_id")),
        sa.UniqueConstraint("public_slug", name=op.f("uq_visits_public_slug")),
    )
    op.create_index(op.f("ix_visits_client_submission_id"), "visits", ["client_submission_id"])
    op.create_index(op.f("ix_visits_moderation_status"), "visits", ["moderation_status"])
    op.create_index(op.f("ix_visits_public_slug"), "visits", ["public_slug"])
    op.create_index(op.f("ix_visits_traveler_id"), "visits", ["traveler_id"])


def downgrade() -> None:
    op.drop_table("visits")
    op.drop_table("travelers")
    sa.Enum(name="moderation_status").drop(op.get_bind(), checkfirst=True)
