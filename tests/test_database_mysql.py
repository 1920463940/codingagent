from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.exc import IntegrityError

from coding_agent.config import load_config
from coding_agent.database.health import check_database_health
from coding_agent.database.models import Conversation, Memory, Message
from coding_agent.database.session import database_session

ROOT = Path(__file__).resolve().parents[1]


def mysql_url() -> str:
    url = os.environ.get("DATABASE_URL", "")
    if not url.startswith("mysql"):
        pytest.skip("DATABASE_URL for MySQL integration tests is not set")
    return url


def alembic_config() -> Config:
    return Config(str(ROOT / "alembic.ini"))


def upgrade_head() -> None:
    command.upgrade(alembic_config(), "head")


@pytest.mark.mysql
def test_mysql_alembic_upgrade_downgrade_and_reupgrade():
    mysql_url()
    upgrade_head()

    inspector = inspect(create_engine(mysql_url(), pool_pre_ping=True))
    assert "conversations" in inspector.get_table_names()
    assert "messages" in inspector.get_table_names()

    command.downgrade(alembic_config(), "-1")
    try:
        downgraded = inspect(create_engine(mysql_url(), pool_pre_ping=True))
        assert "conversations" not in downgraded.get_table_names()
    finally:
        upgrade_head()


@pytest.mark.mysql
def test_mysql_models_constraints_transactions_json_and_health():
    url = mysql_url()
    upgrade_head()
    engine = create_engine(url, pool_pre_ping=True)

    conversation_id = str(uuid.uuid4())
    message_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc)

    with database_session(engine=engine) as session:
        session.add(
            Conversation(
                id=conversation_id,
                title="Integration test",
                status="idle",
                created_at=now,
                updated_at=now,
                revision=0,
            )
        )
        session.add(
            Message(
                id=message_id,
                conversation_id=conversation_id,
                role="assistant",
                content="hello",
                tool_calls_json=[{"id": "call_1", "function": {"name": "bash"}}],
                sequence=1,
                created_at=now,
            )
        )
        session.add(
            Memory(
                id=str(uuid.uuid4()),
                conversation_id=conversation_id,
                content="memory",
                embedding_json=[0.1, 0.2],
                metadata_json={"source": "test"},
                created_at=now,
            )
        )

    with database_session(engine=engine) as session:
        restored = session.get(Message, message_id)
        assert restored is not None
        assert restored.tool_calls_json[0]["id"] == "call_1"
        assert session.scalar(select(func.count()).select_from(Memory)) >= 1

    with pytest.raises(IntegrityError):
        with database_session(engine=engine) as session:
            session.add(
                Message(
                    id=str(uuid.uuid4()),
                    conversation_id=conversation_id,
                    role="user",
                    content="duplicate sequence",
                    sequence=1,
                    created_at=now,
                )
            )

    rollback_id = str(uuid.uuid4())
    with pytest.raises(RuntimeError):
        with database_session(engine=engine) as session:
            session.add(
                Conversation(
                    id=rollback_id,
                    title="Rollback",
                    status="idle",
                    created_at=now,
                    updated_at=now,
                    revision=0,
                )
            )
            raise RuntimeError("rollback")

    with database_session(engine=engine) as session:
        assert session.get(Conversation, rollback_id) is None
        session.delete(session.get(Conversation, conversation_id))

    with database_session(engine=engine) as session:
        assert session.get(Message, message_id) is None

    health = check_database_health(load_config(env={"DATABASE_URL": url}), engine=engine)
    assert health["status"] == "healthy"
    assert health["migration"] == "up_to_date"
