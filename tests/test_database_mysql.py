from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.exc import IntegrityError

from coding_agent.config import load_config
from coding_agent.database.health import check_database_health
from coding_agent.database.models import ChangedFile, ChangeSet, Conversation, Memory, Message, Task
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

    engine = create_engine(mysql_url(), pool_pre_ping=True)
    inspector = inspect(engine)
    assert "conversations" in inspector.get_table_names()
    assert "messages" in inspector.get_table_names()
    changed_file_indexes = {
        index["name"]: index for index in inspector.get_indexes("changed_files")
    }
    assert "ix_changed_files_path" in changed_file_indexes
    with engine.connect() as connection:
        index_rows = connection.execute(
            text("SHOW INDEX FROM changed_files WHERE Key_name = 'ix_changed_files_path'")
        ).mappings()
        path_index = next(row for row in index_rows if row["Column_name"] == "path")
        assert path_index["Sub_part"] == 191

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
    task_id = str(uuid.uuid4())
    change_set_id = str(uuid.uuid4())
    changed_file_id = str(uuid.uuid4())
    full_path = "src/" + "/".join(f"very_long_component_{index:03d}" for index in range(40))
    assert 191 < len(full_path) <= 1024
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
        session.add(
            Task(
                id=task_id,
                conversation_id=conversation_id,
                status="completed",
                user_prompt="change a long path",
                result="ok",
                created_at=now,
                revision=0,
            )
        )
        session.flush()
        session.add(
            ChangeSet(
                id=change_set_id,
                task_id=task_id,
                status="open",
                summary="long path change",
                created_at=now,
            )
        )
        session.flush()
        session.add(
            ChangedFile(
                id=changed_file_id,
                change_set_id=change_set_id,
                path=full_path,
                operation="modify",
                before_content="before",
                after_content="after",
                diff_text="diff",
                created_at=now,
            )
        )

    with database_session(engine=engine) as session:
        restored = session.get(Message, message_id)
        assert restored is not None
        assert restored.tool_calls_json[0]["id"] == "call_1"
        assert session.scalar(select(func.count()).select_from(Memory)) >= 1
        restored_file = session.scalar(select(ChangedFile).where(ChangedFile.path == full_path))
        assert restored_file is not None
        assert restored_file.id == changed_file_id
        assert restored_file.path == full_path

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
