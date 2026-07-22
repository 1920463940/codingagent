from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from coding_agent.config import load_config, redact_url_password
from coding_agent.database.base import Base
from coding_agent.database.health import check_database_health
from coding_agent.database.models import Conversation, Message
from coding_agent.database.session import database_session
from web.backend.app import create_app

MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "20260722_1510_initial_mysql_schema.py"
)


class FakeConnection:
    def __init__(self) -> None:
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, statement):
        self.statements.append(str(statement))


class FakeEngine:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.connection = FakeConnection()

    def connect(self):
        if self.fail:
            raise RuntimeError("db-secret should not be exposed")
        return self.connection


class FakeSession:
    def __init__(self) -> None:
        self.committed = False
        self.rolled_back = False
        self.closed = False

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True

    def close(self) -> None:
        self.closed = True


def test_database_url_password_redaction():
    url = "mysql+pymysql://user:secret-pass@127.0.0.1:3306/coding_agent?charset=utf8mb4"

    assert redact_url_password(url) == (
        "mysql+pymysql://user:***@127.0.0.1:3306/coding_agent?charset=utf8mb4"
    )


def test_database_session_commits_rolls_back_and_closes():
    successful = FakeSession()

    with database_session(session_factory=lambda: successful):
        pass

    assert successful.committed is True
    assert successful.rolled_back is False
    assert successful.closed is True

    failed = FakeSession()
    with pytest.raises(ValueError):
        with database_session(session_factory=lambda: failed):
            raise ValueError("boom")

    assert failed.committed is False
    assert failed.rolled_back is True
    assert failed.closed is True


def test_database_health_success_and_failure_are_structured(tmp_path):
    config = load_config(
        env={"DATABASE_URL": ("mysql+pymysql://user:db-secret@127.0.0.1:3306/coding_agent")},
        workspace_root=tmp_path,
    )

    healthy = check_database_health(
        config,
        engine=FakeEngine(),
        migration_checker=lambda _connection: "up_to_date",
    )
    assert healthy == {
        "status": "healthy",
        "database": "connected",
        "database_type": "mysql",
        "migration": "up_to_date",
    }

    failed = check_database_health(config, engine=FakeEngine(fail=True))
    assert failed["status"] == "degraded"
    assert failed["database"] == "unavailable"
    assert failed["error_code"] == "database_connection_failed"
    assert "db-secret" not in str(failed)


def test_orm_metadata_contains_core_tables_constraints_and_indexes():
    import coding_agent.database.models  # noqa: F401

    tables = Base.metadata.tables
    assert {
        "conversations",
        "messages",
        "tasks",
        "task_events",
        "approvals",
        "change_sets",
        "changed_files",
        "memories",
    }.issubset(tables)

    messages = tables["messages"]
    assert messages.c.conversation_id.foreign_keys
    fk = next(iter(messages.c.conversation_id.foreign_keys))
    assert fk.constraint.name == "fk_messages_conversation_id_conversations"
    assert fk.ondelete == "CASCADE"
    assert "uq_messages_conversation_sequence" in {
        constraint.name for constraint in messages.constraints
    }
    assert "ix_messages_conversation_id" in {index.name for index in messages.indexes}

    approvals = tables["approvals"]
    assert "uq_approvals_task_tool_call" in {
        constraint.name for constraint in approvals.constraints
    }

    changed_files = tables["changed_files"]
    path_column = changed_files.c.path
    assert path_column.type.length == 1024
    path_index = next(
        index for index in changed_files.indexes if index.name == "ix_changed_files_path"
    )
    assert [column.name for column in path_index.columns] == ["path"]
    assert path_index.dialect_options["mysql"]["length"] == 191


def test_initial_migration_uses_changed_file_path_prefix_index():
    migration_source = MIGRATION_PATH.read_text(encoding="utf-8")

    assert 'sa.Column("path", sa.String(length=1024), nullable=False)' in migration_source
    assert '"ix_changed_files_path"' in migration_source
    assert "mysql_length=191" in migration_source


def test_model_repr_does_not_include_large_or_sensitive_content():
    conversation = Conversation(
        id="conv-id",
        title="secret title",
        status="idle",
    )
    message = Message(
        id="msg-id",
        conversation_id="conv-id",
        role="user",
        content="Authorization: bearer-secret",
        sequence=1,
    )

    assert repr(conversation) == "Conversation(id='conv-id')"
    assert repr(message) == "Message(id='msg-id')"
    assert "bearer-secret" not in repr(message)


def test_api_health_response_does_not_expose_database_url_or_password():
    app = create_app(
        database_health_checker=lambda: {
            "status": "degraded",
            "database": "unavailable",
            "database_type": "mysql",
            "error_code": "database_connection_failed",
        }
    )

    payload = TestClient(app).get("/api/health").json()

    assert payload["status"] == "degraded"
    assert "database" in payload
    assert "mysql+pymysql://" not in str(payload)
    assert "coding_agent_password" not in str(payload)
