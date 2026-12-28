"""Add persistent login-attempt buckets.

Revision ID: 0005_login_attempt_buckets
Revises: 0004_weekly_digests
"""
from alembic import op
import sqlalchemy as sa


revision = "0005_login_attempt_buckets"
down_revision = "0004_weekly_digests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "login_attempt_buckets",
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("window_started_at", sa.Integer(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.CheckConstraint("attempt_count > 0", name="ck_login_attempt_count_positive"),
        sa.PrimaryKeyConstraint("key_hash"),
    )
    op.create_index(
        "ix_login_attempt_buckets_window_started_at",
        "login_attempt_buckets",
        ["window_started_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_login_attempt_buckets_window_started_at",
        table_name="login_attempt_buckets",
    )
    op.drop_table("login_attempt_buckets")
