"""Lazy SQLAlchemy Engine creation."""

from __future__ import annotations

import threading
from typing import Any

from sqlalchemy import Engine, create_engine

from coding_agent.config import AppConfig, load_config

_ENGINE_LOCK = threading.Lock()
_ENGINE_CACHE: dict[tuple[Any, ...], Engine] = {}


def _engine_key(config: AppConfig) -> tuple[Any, ...]:
    return (
        config.database_url,
        config.database_pool_size,
        config.database_max_overflow,
        config.database_pool_recycle,
        config.database_echo,
        config.database_connect_timeout,
    )


def get_engine(config: AppConfig | None = None) -> Engine:
    """Return a cached Engine for the provided configuration."""

    effective = config or load_config()
    key = _engine_key(effective)
    with _ENGINE_LOCK:
        engine = _ENGINE_CACHE.get(key)
        if engine is None:
            engine = create_engine(
                effective.database_url,
                echo=effective.database_echo,
                pool_pre_ping=True,
                pool_size=effective.database_pool_size,
                max_overflow=effective.database_max_overflow,
                pool_recycle=effective.database_pool_recycle,
                connect_args={"connect_timeout": effective.database_connect_timeout},
            )
            _ENGINE_CACHE[key] = engine
        return engine


def dispose_engines() -> None:
    """Dispose cached engines. Intended for tests and clean shutdown helpers."""

    with _ENGINE_LOCK:
        engines = list(_ENGINE_CACHE.values())
        _ENGINE_CACHE.clear()
    for engine in engines:
        engine.dispose()
