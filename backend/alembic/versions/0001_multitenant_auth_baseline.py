"""Add tenant-scoped paper ownership and local authentication.

Revision ID: 0001_multitenant_auth
Revises:
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect, text

revision = "0001_multitenant_auth"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.core.config import settings
    from app.db.session import Base
    from app.models import graph, identity, paper, retrieval  # noqa: F401

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    library_tables = {
        "paper_user_states",
        "paper_folders",
        "paper_folder_items",
        "paper_notes",
        "followed_researchers",
        "weekly_digests",
        "login_attempt_buckets",
    }
    Base.metadata.create_all(
        bind=bind,
        checkfirst=True,
        tables=[
            table
            for table in Base.metadata.sorted_tables
            if table.name not in library_tables
        ],
    )

    inspector = inspect(bind)
    if bind.dialect.name == "postgresql" and inspector.has_table("paper_chunks"):
        embedding_column = next(
            column
            for column in inspector.get_columns("paper_chunks")
            if column["name"] == "embedding"
        )
        if str(embedding_column["type"]).lower() in {"json", "jsonb"}:
            from pgvector.sqlalchemy import Vector

            op.alter_column(
                "paper_chunks",
                "embedding",
                existing_type=embedding_column["type"],
                type_=Vector(settings.EMBEDDING_DIMENSIONS),
                postgresql_using="embedding::text::vector",
            )
        embedding_indexes = {
            item["name"] for item in inspect(bind).get_indexes("paper_chunks")
        }
        if "ix_paper_chunks_embedding_hnsw" not in embedding_indexes:
            op.create_index(
                "ix_paper_chunks_embedding_hnsw",
                "paper_chunks",
                ["embedding"],
                postgresql_using="hnsw",
                postgresql_ops={"embedding": "vector_cosine_ops"},
            )

    paper_column_definitions = {
        column["name"]: column for column in inspector.get_columns("papers")
    }
    paper_tenant_column = paper_column_definitions.get("tenant_id")
    paper_tenant_added = paper_tenant_column is None
    if paper_tenant_added:
        op.add_column(
            "papers",
            sa.Column("tenant_id", sa.Integer(), nullable=True),
        )

    bind.execute(
        text(
            "INSERT INTO tenants (name, slug, created_at) "
            "SELECT CAST(:name AS VARCHAR(200)), CAST(:slug AS VARCHAR(80)), CURRENT_TIMESTAMP "
            "WHERE NOT EXISTS (SELECT 1 FROM tenants WHERE slug = CAST(:slug AS VARCHAR(80)))"
        ),
        {"name": "Default Workspace", "slug": "default"},
    )
    default_tenant_id = bind.execute(
        text("SELECT id FROM tenants WHERE slug = 'default'")
    ).scalar_one()
    bind.execute(
        text("UPDATE papers SET tenant_id = :tenant_id WHERE tenant_id IS NULL"),
        {"tenant_id": default_tenant_id},
    )

    paper_foreign_keys = inspector.get_foreign_keys("papers")
    has_tenant_foreign_key = any(
        foreign_key.get("constrained_columns") == ["tenant_id"]
        and foreign_key.get("referred_table") == "tenants"
        for foreign_key in paper_foreign_keys
    )
    if paper_tenant_added or paper_tenant_column["nullable"] or not has_tenant_foreign_key:
        if bind.dialect.name == "postgresql":
            op.alter_column("papers", "tenant_id", nullable=False)
            if not has_tenant_foreign_key:
                op.create_foreign_key(
                    "fk_papers_tenant_id_tenants",
                    "papers",
                    "tenants",
                    ["tenant_id"],
                    ["id"],
                    ondelete="CASCADE",
                )
        else:
            with op.batch_alter_table("papers", recreate="always") as batch:
                batch.alter_column(
                    "tenant_id",
                    existing_type=sa.Integer(),
                    nullable=False,
                )
                if not has_tenant_foreign_key:
                    batch.create_foreign_key(
                        "fk_papers_tenant_id_tenants",
                        "tenants",
                        ["tenant_id"],
                        ["id"],
                        ondelete="CASCADE",
                    )

    indexes = {index["name"]: index for index in inspect(bind).get_indexes("papers")}
    old_hash_index = indexes.get("ix_papers_sha256")
    if old_hash_index and old_hash_index.get("unique"):
        op.drop_index("ix_papers_sha256", table_name="papers")
        indexes.pop("ix_papers_sha256", None)
    if "ix_papers_sha256" not in indexes:
        op.create_index("ix_papers_sha256", "papers", ["sha256"], unique=False)

    indexes = {index["name"]: index for index in inspect(bind).get_indexes("papers")}
    if "ix_papers_tenant_id" not in indexes:
        op.create_index("ix_papers_tenant_id", "papers", ["tenant_id"], unique=False)

    unique_pairs = {
        tuple(item["column_names"])
        for item in inspect(bind).get_unique_constraints("papers")
    }
    if ("tenant_id", "sha256") not in unique_pairs:
        composite_index = indexes.get("uq_papers_tenant_sha256")
        if composite_index is None:
            op.create_index(
                "uq_papers_tenant_sha256",
                "papers",
                ["tenant_id", "sha256"],
                unique=True,
            )

    _scope_graph_table("graph_nodes", "uq_graph_node_type_name", (
        "tenant_id",
        "entity_type",
        "normalized_name",
    ), default_tenant_id)
    _scope_graph_table("graph_aliases", "uq_graph_alias_type_name", (
        "tenant_id",
        "entity_type",
        "normalized_alias",
    ), default_tenant_id)


def _scope_graph_table(
    table_name: str,
    old_constraint_name: str,
    unique_columns: tuple[str, str, str],
    default_tenant_id: int,
) -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    if not inspector.has_table(table_name):
        return
    columns = {column["name"] for column in inspector.get_columns(table_name)}
    if "tenant_id" in columns:
        return

    op.add_column(table_name, sa.Column("tenant_id", sa.Integer(), nullable=True))
    bind.execute(
        text(f"UPDATE {table_name} SET tenant_id = :tenant_id"),
        {"tenant_id": default_tenant_id},
    )
    constraints = {
        constraint.get("name")
        for constraint in inspect(bind).get_unique_constraints(table_name)
    }
    with op.batch_alter_table(
        table_name,
        recreate="always" if bind.dialect.name == "sqlite" else "auto",
    ) as batch:
        if old_constraint_name in constraints:
            batch.drop_constraint(old_constraint_name, type_="unique")
        batch.alter_column("tenant_id", existing_type=sa.Integer(), nullable=False)
        batch.create_foreign_key(
            f"fk_{table_name}_tenant_id_tenants",
            "tenants",
            ["tenant_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch.create_index(f"ix_{table_name}_tenant_id", ["tenant_id"])
        batch.create_unique_constraint(
            f"uq_{table_name}_tenant_scope",
            list(unique_columns),
        )


def downgrade() -> None:
    raise RuntimeError(
        "This migration contains tenant assignments and accounts. "
        "Restore a verified backup to reverse it without losing ownership data."
    )
