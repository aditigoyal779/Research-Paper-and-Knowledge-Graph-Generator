"""Add scholarly metadata and nested paper folders.

Revision ID: 0003_source_metadata
Revises: 0002_private_library
"""
from alembic import op
import sqlalchemy as sa


revision = "0003_source_metadata"
down_revision = "0002_private_library"
branch_labels = None
depends_on = None


PAPER_COLUMNS = (
    sa.Column("source", sa.String(length=24), nullable=False, server_default="upload"),
    sa.Column("source_id", sa.String(length=100), nullable=True),
    sa.Column("doi", sa.String(length=500), nullable=True),
    sa.Column("publication_year", sa.Integer(), nullable=True),
    sa.Column("publication_date", sa.Date(), nullable=True),
    sa.Column("publication_type", sa.String(length=100), nullable=True),
    sa.Column("cited_by_count", sa.Integer(), nullable=False, server_default="0"),
    sa.Column("authors", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    sa.Column("topics", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    sa.Column("abstract", sa.Text(), nullable=True),
    sa.Column("landing_url", sa.Text(), nullable=True),
    sa.Column("pdf_url", sa.Text(), nullable=True),
    sa.Column("referenced_works", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
)


def upgrade() -> None:
    bind = op.get_bind()
    paper_columns = {item["name"]: item for item in sa.inspect(bind).get_columns("papers")}
    for column in PAPER_COLUMNS:
        if column.name not in paper_columns:
            op.add_column("papers", column)

    for name in ("filename", "sha256", "storage_path"):
        if name in paper_columns and not paper_columns[name]["nullable"]:
            existing_type = paper_columns[name]["type"]
            if bind.dialect.name == "postgresql":
                op.alter_column(
                    "papers",
                    name,
                    existing_type=existing_type,
                    nullable=True,
                )
            else:
                with op.batch_alter_table("papers") as batch:
                    batch.alter_column(
                        name,
                        existing_type=existing_type,
                        nullable=True,
                    )

    unique_constraints = {
        item.get("name")
        for item in sa.inspect(bind).get_unique_constraints("papers")
    }
    indexes = {
        item["name"]
        for item in sa.inspect(bind).get_indexes("papers")
    }
    if (
        "uq_papers_tenant_source_id" not in unique_constraints
        and "uq_papers_tenant_source_id" not in indexes
    ):
        op.create_index(
            "uq_papers_tenant_source_id",
            "papers",
            ["tenant_id", "source", "source_id"],
            unique=True,
        )

    folder_columns = {
        item["name"] for item in sa.inspect(bind).get_columns("paper_folders")
    }
    if "parent_id" not in folder_columns:
        if bind.dialect.name == "sqlite":
            with op.batch_alter_table("paper_folders") as batch:
                batch.add_column(sa.Column("parent_id", sa.Integer(), nullable=True))
                batch.create_foreign_key(
                    "fk_paper_folders_parent_id",
                    "paper_folders",
                    ["parent_id"],
                    ["id"],
                    ondelete="CASCADE",
                )
        else:
            op.add_column(
                "paper_folders",
                sa.Column(
                    "parent_id",
                    sa.Integer(),
                    sa.ForeignKey("paper_folders.id", ondelete="CASCADE"),
                    nullable=True,
                ),
            )
    folder_indexes = {
        item["name"] for item in sa.inspect(bind).get_indexes("paper_folders")
    }
    if "ix_paper_folders_parent_id" not in folder_indexes:
        op.create_index("ix_paper_folders_parent_id", "paper_folders", ["parent_id"])


def downgrade() -> None:
    bind = op.get_bind()
    metadata_only_count = bind.execute(
        sa.text("SELECT COUNT(*) FROM papers WHERE status = 'metadata_only'")
    ).scalar_one()
    if metadata_only_count:
        raise RuntimeError(
            "Cannot downgrade while metadata-only papers exist; export or remove them first."
        )

    folder_indexes = {
        item["name"] for item in sa.inspect(bind).get_indexes("paper_folders")
    }
    if "ix_paper_folders_parent_id" in folder_indexes:
        op.drop_index("ix_paper_folders_parent_id", table_name="paper_folders")
    if "parent_id" in {
        item["name"] for item in sa.inspect(bind).get_columns("paper_folders")
    }:
        with op.batch_alter_table("paper_folders") as batch:
            batch.drop_column("parent_id")

    indexes = {item["name"] for item in sa.inspect(bind).get_indexes("papers")}
    if "uq_papers_tenant_source_id" in indexes:
        op.drop_index("uq_papers_tenant_source_id", table_name="papers")
    elif any(
        item.get("name") == "uq_papers_tenant_source_id"
        for item in sa.inspect(bind).get_unique_constraints("papers")
    ):
        with op.batch_alter_table("papers") as batch:
            batch.drop_constraint("uq_papers_tenant_source_id", type_="unique")
    paper_columns = {item["name"] for item in sa.inspect(bind).get_columns("papers")}
    for column in reversed(PAPER_COLUMNS):
        if column.name in paper_columns:
            with op.batch_alter_table("papers") as batch:
                batch.drop_column(column.name)

    paper_columns = {item["name"]: item for item in sa.inspect(bind).get_columns("papers")}
    for name in ("filename", "sha256", "storage_path"):
        column = paper_columns.get(name)
        if column is not None and column["nullable"]:
            existing_type = column["type"]
            if bind.dialect.name == "postgresql":
                op.alter_column(
                    "papers",
                    name,
                    existing_type=existing_type,
                    nullable=False,
                )
            else:
                with op.batch_alter_table("papers") as batch:
                    batch.alter_column(
                        name,
                        existing_type=existing_type,
                        nullable=False,
                    )
