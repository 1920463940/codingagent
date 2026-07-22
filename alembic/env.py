"""Alembic environment for codingAgent MySQL schema."""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from coding_agent.config import load_config
from coding_agent.database.base import Base
import coding_agent.database.models  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

app_config = load_config()
config.set_main_option("sqlalchemy.url", app_config.database_url)
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations without a live DB connection."""

    context.configure(
        url=app_config.database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations with a live DB connection."""

    connectable = create_engine(
        app_config.database_url,
        poolclass=pool.NullPool,
        pool_pre_ping=True,
        echo=app_config.database_echo,
        connect_args={"connect_timeout": app_config.database_connect_timeout},
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()

    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
