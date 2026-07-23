from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import os
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from coding_agent.config import load_config
from coding_agent.database.health import check_database_health
from coding_agent.database.models import ChangedFile, ChangeSet, Conversation, Memory, Message, Task
from coding_agent.database.session import database_session
from coding_agent.repositories import ConversationConflictError, ConversationRecord
from coding_agent.repositories.migration import migrate_conversations_from_json
from coding_agent.repositories.mysql_conversation_repository import MySQLConversationRepository
from web.backend.conversation_store import ConversationStore

ROOT = Path(__file__).resolve().parents[1]


def mysql_url() -> str:
    url = os.environ.get("DATABASE_URL", "")
    if not url.startswith("mysql"):
        pytest.skip("DATABASE_URL for MySQL integration tests is not set")
    try:
        engine = create_engine(url, pool_pre_ping=True)
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        pytest.skip("DATABASE_URL for MySQL integration tests is not reachable")
    return url


def alembic_config() -> Config:
    return Config(str(ROOT / "alembic.ini"))


def upgrade_head() -> None:
    mysql_url()
    command.upgrade(alembic_config(), "head")


def mysql_repository() -> MySQLConversationRepository:
    return MySQLConversationRepository(load_config(env={"DATABASE_URL": mysql_url()}))


def mysql_record(
    conversation_id: str | None = None,
    title: str = "MySQL conversation",
    session_state: dict | None = None,
):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return ConversationRecord(
        id=conversation_id or str(uuid.uuid4()),
        title=title,
        status="idle",
        created_at=now,
        updated_at=now,
        revision=0,
        session_state=session_state
        or {
            "schema_version": 1,
            "system_prompt": "system",
            "messages": [{"role": "system", "content": "system"}],
        },
    )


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


@pytest.mark.mysql
def test_mysql_conversation_repository_round_trip_rename_and_delete():
    upgrade_head()
    repo = mysql_repository()
    long_text = "line\n" + "x" * 5000
    record = mysql_record(
        session_state={
            "schema_version": 1,
            "system_prompt": "system",
            "messages": [
                {"role": "system", "content": "system"},
                {"role": "system", "content": "History summary:\nprevious context"},
                {"role": "user", "content": "hello"},
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "read_file", "arguments": '{"path":"README.md"}'},
                        }
                    ],
                },
                {"role": "tool", "tool_call_id": "call_1", "content": ""},
                {"role": "assistant", "content": long_text},
            ],
        }
    )
    created = repo.create_conversation(record)

    assert created.session_state == record.session_state
    assert any(summary.id == created.id for summary in repo.list_conversations())

    renamed = repo.rename_conversation(created.id, "Renamed", created.revision)
    assert renamed.title == "Renamed"
    assert renamed.revision == created.revision + 1

    saved = repo.save_session_state(
        created.id,
        renamed.revision,
        {
            "schema_version": 1,
            "system_prompt": "system",
            "messages": [
                {"role": "system", "content": "system"},
                {"role": "user", "content": "after clear"},
            ],
        },
        status="completed",
    )
    assert saved.status == "completed"
    assert saved.session_state["messages"] == [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "after clear"},
    ]

    assert repo.delete_conversation(created.id) is True
    assert repo.conversation_exists(created.id) is False


@pytest.mark.mysql
def test_mysql_conversation_repository_concurrent_revision_conflict():
    upgrade_head()
    repo = mysql_repository()
    created = repo.create_conversation(mysql_record())

    def save_message(content: str) -> str:
        try:
            repo.save_session_state(
                created.id,
                created.revision,
                {
                    "schema_version": 1,
                    "system_prompt": "system",
                    "messages": [
                        {"role": "system", "content": "system"},
                        {"role": "user", "content": content},
                    ],
                },
            )
            return "saved"
        except ConversationConflictError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(save_message, ["first", "second"]))

    assert sorted(outcomes) == ["conflict", "saved"]
    repo.delete_conversation(created.id)


@pytest.mark.mysql
def test_mysql_json_conversation_migration_idempotent_and_conflict_safe(tmp_path):
    upgrade_head()
    repo = mysql_repository()
    data_dir = tmp_path / ".web-data"
    source = ConversationStore(data_dir)
    record = mysql_record(title="Migrated")
    source.save(
        {
            "id": record.id,
            "title": record.title,
            "status": record.status,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
            "revision": 7,
            "session_state": record.session_state,
            "trace_text": "ignored runtime state",
        }
    )

    dry_run = migrate_conversations_from_json(
        source_data_dir=data_dir,
        target_repository=repo,
        dry_run=True,
    )
    assert dry_run.imported == 1
    assert repo.conversation_exists(record.id) is False

    imported = migrate_conversations_from_json(source_data_dir=data_dir, target_repository=repo)
    assert imported.imported == 1
    assert repo.get_conversation(record.id).revision == 0

    repeated = migrate_conversations_from_json(source_data_dir=data_dir, target_repository=repo)
    assert repeated.skipped == 1

    changed = repo.rename_conversation(record.id, "Changed in MySQL", expected_revision=0)
    conflicted = migrate_conversations_from_json(source_data_dir=data_dir, target_repository=repo)
    assert conflicted.conflicted == 1
    assert repo.get_conversation(record.id).revision == changed.revision

    repo.delete_conversation(record.id)
