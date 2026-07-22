"""Database health checks."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, text

from coding_agent.config import AppConfig, load_config
from coding_agent.database.engine import get_engine


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _database_type(config: AppConfig) -> str:
    return "mysql" if config.database_url.startswith("mysql") else "unknown"


def _migration_status(connection: Any, project_root: Path | None = None) -> str:
    root = project_root or _project_root()
    alembic_config = Config(str(root / "alembic.ini"))
    script = ScriptDirectory.from_config(alembic_config)
    expected_heads = set(script.get_heads())
    current_heads = set(MigrationContext.configure(connection).get_current_heads())
    return "up_to_date" if current_heads == expected_heads else "not_current"


def check_database_health(
    config: AppConfig | None = None,
    *,
    engine: Engine | None = None,
    migration_checker: Callable[[Any], str] | None = None,
) -> dict[str, Any]:
    """Return a redacted structured database health result."""

    effective = config or load_config()
    database_type = _database_type(effective)
    try:
        selected_engine = engine or get_engine(effective)
        with selected_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            migration = (
                migration_checker(connection)
                if migration_checker is not None
                else _migration_status(connection)
            )
    except Exception as exc:
        return {
            "status": "degraded",
            "database": "unavailable",
            "database_type": database_type,
            "error_code": "database_connection_failed",
            "error_type": type(exc).__name__,
        }

    if migration != "up_to_date":
        return {
            "status": "degraded",
            "database": "connected",
            "database_type": database_type,
            "migration": migration,
            "error_code": "database_migration_not_current",
        }

    return {
        "status": "healthy",
        "database": "connected",
        "database_type": database_type,
        "migration": "up_to_date",
    }
