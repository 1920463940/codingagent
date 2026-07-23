from __future__ import annotations

import json
from datetime import datetime, timezone
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from agent import Agent
from coding_agent.database.base import Base
import coding_agent.database.models  # noqa: F401
from coding_agent.database.models import Message
from coding_agent.repositories import (
    ConversationConflictError,
    ConversationNotFoundError,
    ConversationRecord,
    ConversationStorageUnavailableError,
    MySQLConversationRepository,
    RuntimeStateStore,
)
from coding_agent.repositories.migration import (
    conversation_fingerprint,
    migrate_conversations_from_json,
)
from context import ContextManager
from session import AgentSession
from web.backend.app import create_app
from web.backend.conversation_manager import ConversationManager
from web.backend.conversation_store import ConversationStore
from web.backend.web_session import WebSessionAdapter


class EmptyLLM:
    def chat(self, **_kwargs):
        raise AssertionError("LLM should not be called")


class EmptyTools:
    def to_schemas(self):
        return []

    def invoke(self, _name, _args):
        return "ok"


def sqlite_repository():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return MySQLConversationRepository(session_factory=factory), engine


def session_state(messages=None):
    return {
        "schema_version": 1,
        "system_prompt": "system",
        "messages": messages
        or [
            {"role": "system", "content": "system"},
            {"role": "user", "content": "hello"},
        ],
    }


def conversation_record(conversation_id: str | None = None, **overrides):
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    record = ConversationRecord(
        id=conversation_id or str(uuid.uuid4()),
        title="Conversation",
        status="idle",
        created_at=now,
        updated_at=now,
        revision=0,
        session_state=session_state(),
    )
    for key, value in overrides.items():
        setattr(record, key, value)
    return record


def test_mysql_repository_save_returns_new_revision_and_rejects_old_revision():
    repo, _engine = sqlite_repository()
    created = repo.create_conversation(conversation_record())

    saved = repo.save_session_state(
        created.id,
        created.revision,
        session_state(
            [
                {"role": "system", "content": "system"},
                {"role": "user", "content": "hello"},
                {"role": "assistant", "content": ""},
            ]
        ),
        status="completed",
    )

    assert saved.revision == created.revision + 1
    assert saved.status == "completed"
    with pytest.raises(ConversationConflictError):
        repo.save_session_state(created.id, created.revision, saved.session_state or {})


def test_manager_updates_memory_revision_after_repository_save(tmp_path):
    repo, _engine = sqlite_repository()
    manager = ConversationManager(
        repository=repo,
        runtime_store=RuntimeStateStore(tmp_path / ".web-data"),
        data_root=tmp_path / ".web-data",
        session_factory=lambda: AgentSession(Agent(EmptyLLM(), EmptyTools(), "system")),
    )

    task = manager.create_task()
    record = manager._records[task.id]
    first_revision = record["revision"]
    record["session_state"] = session_state()
    manager._save_record_locked(record)
    assert record["revision"] == first_revision + 1

    manager._save_record_locked(record)
    assert record["revision"] == first_revision + 2


def test_mysql_repository_list_does_not_load_messages():
    repo, engine = sqlite_repository()
    repo.create_conversation(conversation_record())
    statements: list[str] = []

    @event.listens_for(engine, "before_cursor_execute")
    def capture(_conn, _cursor, statement, _parameters, _context, _executemany):
        statements.append(statement)

    summaries = repo.list_conversations()

    assert len(summaries) == 1
    assert not any("messages" in statement.casefold() for statement in statements)


def test_summary_tool_chain_and_content_round_trip_through_repository():
    repo, _engine = sqlite_repository()
    agent = Agent(EmptyLLM(), EmptyTools(), "system")
    session = AgentSession(agent, context_manager=ContextManager(max_tokens=1000))
    session.messages = [
        {"role": "system", "content": "system"},
        {"role": "system", "content": "History summary:\n旧上下文"},
        {"role": "user", "content": "多行\n代码\n"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "bash", "arguments": '{"command":"pytest"}'},
                }
            ],
        },
        {"role": "tool", "tool_call_id": "call_1", "content": ""},
        {"role": "assistant", "content": "完成"},
    ]
    exported = session.export_state()
    created = repo.create_conversation(conversation_record(session_state=exported))

    restored_session = AgentSession(
        Agent(EmptyLLM(), EmptyTools(), "system"),
        context_manager=ContextManager(max_tokens=1000),
    )
    restored_session.restore_state(repo.get_conversation(created.id).session_state or {})

    assert restored_session.export_state() == exported


def test_mysql_repository_rebuilds_messages_after_clear():
    repo, _engine = sqlite_repository()
    created = repo.create_conversation(
        conversation_record(
            session_state=session_state(
                [
                    {"role": "system", "content": "system"},
                    {"role": "user", "content": "hello"},
                    {"role": "assistant", "content": "hi"},
                ]
            )
        )
    )

    saved = repo.save_session_state(
        created.id,
        created.revision,
        session_state([{"role": "system", "content": "system"}]),
    )

    assert saved.revision == created.revision + 1
    assert saved.session_state == session_state([{"role": "system", "content": "system"}])


def test_mysql_repository_save_failure_preserves_old_messages(monkeypatch):
    repo, _engine = sqlite_repository()
    created = repo.create_conversation(
        conversation_record(
            session_state=session_state(
                [
                    {"role": "system", "content": "system"},
                    {"role": "user", "content": "before"},
                ]
            )
        )
    )

    def broken_sync(session, conversation_id, _state):
        session.execute(delete(Message).where(Message.conversation_id == conversation_id))
        raise RuntimeError("forced failure")

    monkeypatch.setattr(repo, "_sync_messages", broken_sync)

    with pytest.raises(RuntimeError, match="forced failure"):
        repo.save_session_state(
            created.id,
            created.revision,
            session_state([{"role": "system", "content": "system"}]),
        )

    assert repo.get_conversation(created.id).session_state == created.session_state


def test_runtime_sidecar_rejects_message_state_keys(tmp_path):
    store = RuntimeStateStore(tmp_path / ".web-data")
    conversation_id = str(uuid.uuid4())

    store.save(
        conversation_id,
        {"selected_skills": ["demo"], "terminal_outputs": [{"text": "ok"}]},
    )
    payload = json.loads(
        (tmp_path / ".web-data" / "runtime" / f"{conversation_id}.json").read_text(encoding="utf-8")
    )
    assert payload["schema_version"] == 1
    assert payload["conversation_id"] == conversation_id
    assert payload["runtime_state"]["selected_skills"] == ["demo"]
    assert "messages" not in payload
    assert "session_state" not in payload["runtime_state"]
    assert "summary" not in payload["runtime_state"]
    assert "system_prompt" not in payload["runtime_state"]

    with pytest.raises(Exception):
        store.save(conversation_id, {"session_state": {"messages": []}})


def test_migration_fingerprint_ignores_runtime_revision_and_timestamps():
    base = conversation_record(runtime_state={"trace_text": "old"})
    same_business = conversation_record(
        conversation_id=base.id,
        revision=99,
        updated_at="2099-01-01T00:00:00+00:00",
        runtime_state={"terminal_outputs": [{"text": "changed"}]},
        session_state=base.session_state,
    )

    assert conversation_fingerprint(base) == conversation_fingerprint(same_business)

    changed = conversation_record(conversation_id=base.id, session_state=session_state())
    changed.title = "Different"
    assert conversation_fingerprint(base) != conversation_fingerprint(changed)


def test_migration_counts_corrupt_json_without_blocking_valid_records(tmp_path):
    data_dir = tmp_path / ".web-data"
    source = ConversationStore(data_dir)
    record = conversation_record()
    source.save(
        {
            "id": record.id,
            "title": record.title,
            "status": record.status,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
            "revision": record.revision,
            "session_state": record.session_state,
        }
    )
    (data_dir / "conversations" / f"{uuid.uuid4()}.json").write_text(
        "{not json",
        encoding="utf-8",
    )

    target = FakeTargetRepository()
    stats = migrate_conversations_from_json(
        source_data_dir=data_dir,
        target_repository=target,
    )

    assert stats.scanned == 1
    assert stats.imported == 1
    assert stats.failed == 1


class FakeTargetRepository:
    backend_name = "mysql"

    def __init__(self):
        self.records: dict[str, ConversationRecord] = {}
        self.created = 0

    def list_conversations(self):
        return []

    def create_conversation(self, record):
        self.created += 1
        self.records[record.id] = record
        return record

    def get_conversation(self, conversation_id):
        try:
            return self.records[conversation_id]
        except KeyError as exc:
            raise ConversationNotFoundError(conversation_id) from exc

    def rename_conversation(self, conversation_id, title, expected_revision):
        raise NotImplementedError

    def save_session_state(self, conversation_id, expected_revision, state, **_kwargs):
        raise NotImplementedError

    def delete_conversation(self, conversation_id):
        return self.records.pop(conversation_id, None) is not None

    def conversation_exists(self, conversation_id):
        return conversation_id in self.records


def test_json_migration_dry_run_limit_and_conflict_handling(tmp_path):
    data_dir = tmp_path / ".web-data"
    source = ConversationStore(data_dir)
    record = conversation_record()
    source.save(
        {
            "id": record.id,
            "title": record.title,
            "status": record.status,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
            "revision": 12,
            "session_state": record.session_state,
            "trace_text": "runtime only",
        }
    )
    target = FakeTargetRepository()

    dry = migrate_conversations_from_json(
        source_data_dir=data_dir,
        target_repository=target,
        dry_run=True,
    )
    assert dry.as_dict() == {
        "scanned": 1,
        "imported": 1,
        "skipped": 0,
        "conflicted": 0,
        "failed": 0,
    }
    assert target.created == 0

    zero = migrate_conversations_from_json(
        source_data_dir=data_dir,
        target_repository=target,
        dry_run=True,
        limit=0,
    )
    assert zero.scanned == 0

    imported = migrate_conversations_from_json(
        source_data_dir=data_dir,
        target_repository=target,
    )
    assert imported.imported == 1

    repeated = migrate_conversations_from_json(
        source_data_dir=data_dir,
        target_repository=target,
    )
    assert repeated.skipped == 1

    target.records[record.id].title = "Changed elsewhere"
    conflict = migrate_conversations_from_json(
        source_data_dir=data_dir,
        target_repository=target,
    )
    assert conflict.conflicted == 1

    with pytest.raises(Exception):
        migrate_conversations_from_json(
            source_data_dir=data_dir,
            target_repository=target,
            limit=-1,
        )
    with pytest.raises(Exception):
        migrate_conversations_from_json(
            source_data_dir=tmp_path / "missing",
            target_repository=target,
        )


class UnavailableRepository:
    backend_name = "mysql"

    def list_conversations(self):
        raise ConversationStorageUnavailableError("database is down")


def test_mysql_backend_health_can_degrade_while_conversation_api_returns_503(tmp_path):
    client = TestClient(
        create_app(
            adapter_factory=lambda: WebSessionAdapter(
                data_root=tmp_path / ".web-data",
                repository=UnavailableRepository(),
                runtime_store=RuntimeStateStore(tmp_path / ".web-data"),
            ),
            database_health_checker=lambda: {
                "status": "degraded",
                "database": "unavailable",
                "database_type": "mysql",
                "error_code": "database_connection_failed",
            },
        )
    )

    assert client.get("/api/health").json()["status"] == "degraded"
    response = client.get("/api/tasks")
    assert response.status_code == 503
    assert "database" not in str(response.json()).casefold()
