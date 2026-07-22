"""Database Session helpers."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from coding_agent.config import AppConfig
from coding_agent.database.engine import get_engine


def make_session_factory(
    config: AppConfig | None = None,
    *,
    engine: Engine | None = None,
) -> sessionmaker[Session]:
    """Create a SQLAlchemy Session factory for the selected Engine."""

    bind = engine or get_engine(config)
    return sessionmaker(bind=bind, autoflush=False, expire_on_commit=False)


@contextmanager
def database_session(
    config: AppConfig | None = None,
    *,
    engine: Engine | None = None,
    session_factory: Any | None = None,
) -> Iterator[Session]:
    """Yield a Session that commits on success and rolls back on failure."""

    factory = session_factory or make_session_factory(config, engine=engine)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
