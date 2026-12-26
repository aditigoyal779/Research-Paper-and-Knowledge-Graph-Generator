from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect

from app.core.config import settings, validate_runtime_configuration
from app.db.session import engine


def _alembic_config() -> Config:
    backend_dir = Path(__file__).resolve().parents[2]
    config = Config(str(backend_dir / "alembic.ini"))
    config.set_main_option("script_location", str(backend_dir / "alembic"))
    config.set_main_option("sqlalchemy.url", settings.DATABASE_URL.replace("%", "%%"))
    return config


def current_revision(connection=None) -> str | None:
    if connection is not None:
        if not inspect(connection).has_table("alembic_version"):
            return None
        return connection.exec_driver_sql(
            "SELECT version_num FROM alembic_version"
        ).scalar_one_or_none()
    if not inspect(engine).has_table("alembic_version"):
        return None
    with engine.connect() as connection:
        return connection.exec_driver_sql(
            "SELECT version_num FROM alembic_version"
        ).scalar_one_or_none()


def schema_is_current(connection=None) -> bool:
    config = _alembic_config()
    return current_revision(connection) == ScriptDirectory.from_config(config).get_current_head()


def migrate_database() -> None:
    validate_runtime_configuration()
    config = _alembic_config()
    if not settings.AUTO_MIGRATE:
        if current_revision() != ScriptDirectory.from_config(config).get_current_head():
            raise RuntimeError(
                "Database schema is not current. Run `alembic upgrade head` before starting the API."
            )
        return
    command.upgrade(config, "head")
