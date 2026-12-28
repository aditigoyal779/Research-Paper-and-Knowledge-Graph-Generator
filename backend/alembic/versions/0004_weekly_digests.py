"""Persist scheduled weekly research digests.

Revision ID: 0004_weekly_digests
Revises: 0003_source_metadata
"""
from alembic import op
import sqlalchemy as sa


revision = "0004_weekly_digests"
down_revision = "0003_source_metadata"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "weekly_digests",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "tenant_id",
            sa.Integer(),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("theme", sa.Text(), nullable=True),
        sa.Column(
            "recommendations",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
        sa.Column(
            "email_status",
            sa.String(length=32),
            nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "email_sent_user_ids",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
        sa.Column("email_last_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tenant_id",
            "week_start",
            name="uq_weekly_digests_tenant_week",
        ),
    )
    op.create_index(
        "ix_weekly_digests_tenant_id",
        "weekly_digests",
        ["tenant_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_weekly_digests_tenant_id", table_name="weekly_digests")
    op.drop_table("weekly_digests")
