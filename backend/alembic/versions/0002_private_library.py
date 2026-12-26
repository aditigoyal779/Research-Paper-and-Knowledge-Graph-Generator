"""Add user-private paper library actions and researcher follows.

Revision ID: 0002_private_library
Revises: 0001_multitenant_auth
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_private_library"
down_revision = "0001_multitenant_auth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "paper_user_states",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("paper_id", sa.Integer(), sa.ForeignKey("papers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("saved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("feedback", sa.String(length=12), nullable=True),
        sa.CheckConstraint(
            "feedback IS NULL OR feedback IN ('positive', 'negative')",
            name="ck_paper_user_state_feedback",
        ),
        sa.UniqueConstraint("tenant_id", "user_id", "paper_id", name="uq_paper_user_state"),
    )
    op.create_index("ix_paper_user_states_tenant_id", "paper_user_states", ["tenant_id"])
    op.create_index("ix_paper_user_states_user_id", "paper_user_states", ["user_id"])
    op.create_index("ix_paper_user_states_paper_id", "paper_user_states", ["paper_id"])

    op.create_table(
        "paper_folders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("color", sa.String(length=24), nullable=False, server_default="violet"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("tenant_id", "user_id", "name", name="uq_paper_folder_owner_name"),
    )
    op.create_index("ix_paper_folders_tenant_id", "paper_folders", ["tenant_id"])
    op.create_index("ix_paper_folders_user_id", "paper_folders", ["user_id"])

    op.create_table(
        "paper_folder_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("folder_id", sa.Integer(), sa.ForeignKey("paper_folders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("paper_id", sa.Integer(), sa.ForeignKey("papers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("folder_id", "paper_id", name="uq_paper_folder_item"),
    )
    op.create_index("ix_paper_folder_items_tenant_id", "paper_folder_items", ["tenant_id"])
    op.create_index("ix_paper_folder_items_user_id", "paper_folder_items", ["user_id"])
    op.create_index("ix_paper_folder_items_folder_id", "paper_folder_items", ["folder_id"])
    op.create_index("ix_paper_folder_items_paper_id", "paper_folder_items", ["paper_id"])

    op.create_table(
        "paper_notes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("paper_id", sa.Integer(), sa.ForeignKey("papers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_paper_notes_tenant_id", "paper_notes", ["tenant_id"])
    op.create_index("ix_paper_notes_user_id", "paper_notes", ["user_id"])
    op.create_index("ix_paper_notes_paper_id", "paper_notes", ["paper_id"])

    op.create_table(
        "followed_researchers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("researcher_id", sa.Integer(), sa.ForeignKey("graph_nodes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "tenant_id",
            "user_id",
            "researcher_id",
            name="uq_followed_researcher_owner",
        ),
    )
    op.create_index("ix_followed_researchers_tenant_id", "followed_researchers", ["tenant_id"])
    op.create_index("ix_followed_researchers_user_id", "followed_researchers", ["user_id"])
    op.create_index("ix_followed_researchers_researcher_id", "followed_researchers", ["researcher_id"])


def downgrade() -> None:
    op.drop_table("followed_researchers")
    op.drop_table("paper_notes")
    op.drop_table("paper_folder_items")
    op.drop_table("paper_folders")
    op.drop_table("paper_user_states")
