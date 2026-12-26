from pathlib import Path

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.identity import Tenant
from app.models.paper import Paper


def _upgrade(database_path: Path) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    config = Config(str(backend_dir / "alembic.ini"))
    config.set_main_option("script_location", str(backend_dir / "alembic"))
    command.upgrade(config, "head")


def test_migration_backfills_legacy_rows_and_scopes_deduplication(
    tmp_path,
    monkeypatch,
):
    database_path = tmp_path / "legacy.sqlite"
    engine = create_engine(f"sqlite:///{database_path}")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE papers (id INTEGER PRIMARY KEY, title VARCHAR(500), "
            "filename VARCHAR(255), sha256 VARCHAR(64), storage_path TEXT, "
            "page_count INTEGER, extracted_text TEXT, status VARCHAR(40), created_at DATETIME)"
        ))
        connection.execute(text("CREATE UNIQUE INDEX ix_papers_sha256 ON papers (sha256)"))
        for paper_id in range(1, 46):
            connection.execute(
                text(
                    "INSERT INTO papers (id, title, filename, sha256, storage_path, "
                    "page_count, extracted_text, status, created_at) "
                    "VALUES (:id, :title, :filename, :sha, :path, 1, '[PAGE 1] text', "
                    "'processed', CURRENT_TIMESTAMP)"
                ),
                {
                    "id": paper_id,
                    "title": f"Paper {paper_id}",
                    "filename": f"{paper_id}.pdf",
                    "sha": f"{paper_id:064x}",
                    "path": f"{paper_id}.pdf",
                },
            )
        connection.execute(text(
            "CREATE TABLE graph_nodes (id INTEGER PRIMARY KEY, "
            "entity_type VARCHAR(40) NOT NULL, canonical_name VARCHAR(500) NOT NULL, "
            "normalized_name VARCHAR(500) NOT NULL, properties JSON NOT NULL, "
            "CONSTRAINT uq_graph_node_type_name UNIQUE (entity_type, normalized_name))"
        ))
        connection.execute(text(
            "INSERT INTO graph_nodes VALUES (1, 'Dataset', 'LegacyData', 'legacydata', '{}')"
        ))
        connection.execute(text(
            "CREATE TABLE graph_aliases (id INTEGER PRIMARY KEY, "
            "entity_type VARCHAR(40) NOT NULL, node_id INTEGER NOT NULL, "
            "alias VARCHAR(500) NOT NULL, normalized_alias VARCHAR(500) NOT NULL, "
            "CONSTRAINT uq_graph_alias_type_name UNIQUE (entity_type, normalized_alias))"
        ))
        connection.execute(text(
            "INSERT INTO graph_aliases VALUES (1, 'Dataset', 1, 'Legacy Data', 'legacy data')"
        ))

    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{database_path}")
    try:
        _upgrade(database_path)
        _upgrade(database_path)
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT COUNT(*) FROM papers WHERE tenant_id = 1")
            ).scalar_one() == 45
            assert connection.execute(
                text("SELECT tenant_id FROM graph_nodes WHERE id = 1")
            ).scalar_one() == 1
            assert connection.execute(
                text("SELECT tenant_id FROM graph_aliases WHERE id = 1")
            ).scalar_one() == 1
            paper_indexes = {
                item["name"]: item["unique"]
                for item in inspect(connection).get_indexes("papers")
            }
            assert paper_indexes["ix_papers_sha256"] == 0
            assert paper_indexes["uq_papers_tenant_sha256"] == 1

        with Session(engine) as db:
            tenant = db.get(Tenant, 1)
            assert tenant is not None and tenant.slug == "default"
            db.add(Tenant(name="Separate", slug="separate"))
            db.flush()
            db.add(Paper(
                tenant_id=2,
                filename="same-content.pdf",
                sha256=f"{1:064x}",
                storage_path="same-content.pdf",
            ))
            db.commit()
            db.add(Paper(
                tenant_id=1,
                filename="duplicate.pdf",
                sha256=f"{1:064x}",
                storage_path="duplicate.pdf",
            ))
            with pytest.raises(IntegrityError):
                db.commit()
    finally:
        engine.dispose()


def test_migration_creates_fresh_schema(tmp_path, monkeypatch):
    database_path = tmp_path / "fresh.sqlite"
    engine = create_engine(f"sqlite:///{database_path}")
    monkeypatch.setattr(settings, "DATABASE_URL", f"sqlite:///{database_path}")
    try:
        _upgrade(database_path)
        with engine.connect() as connection:
            assert inspect(connection).has_table("auth_sessions")
            assert inspect(connection).has_table("papers")
            assert inspect(connection).has_table("paper_user_states")
            assert inspect(connection).has_table("paper_folders")
            assert inspect(connection).has_table("paper_folder_items")
            assert inspect(connection).has_table("paper_notes")
            assert inspect(connection).has_table("followed_researchers")
            assert connection.execute(
                text("SELECT slug FROM tenants")
            ).scalar_one() == "default"
    finally:
        engine.dispose()
