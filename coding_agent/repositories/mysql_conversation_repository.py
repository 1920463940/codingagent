"""MySQL-backed conversation repository."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import uuid
from typing import Any

from sqlalchemy import Select, delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from coding_agent.config import AppConfig
from coding_agent.database.engine import get_engine
from coding_agent.database.models import Conversation, Message
from coding_agent.database.session import make_session_factory
from coding_agent.repositories.conversation_repository import (
    ConversationAlreadyExistsError,
    ConversationConflictError,
    ConversationNotFoundError,
    ConversationRecord,
    ConversationStorageUnavailableError,
    ConversationSummary,
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime | str | None) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse_datetime(value: str | datetime | None) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    normalized = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return _utc_now()
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _validate_id(conversation_id: str) -> str:
    parsed = str(uuid.UUID(str(conversation_id)))
    if parsed != str(conversation_id):
        raise ConversationNotFoundError(f"conversation not found: {conversation_id}")
    return parsed


def _summary(row: Conversation) -> ConversationSummary:
    return ConversationSummary(
        id=row.id,
        title=row.title,
        status=row.status,
        created_at=_iso(row.created_at),
        updated_at=_iso(row.updated_at),
        last_active_at=_iso(row.last_active_at) if row.last_active_at else None,
        revision=row.revision,
        legacy_snapshot=False,
    )


def _message_from_state(conversation_id: str, sequence: int, item: dict[str, Any]) -> Message:
    return Message(
        id=str(uuid.uuid4()),
        conversation_id=conversation_id,
        role=str(item.get("role") or "assistant"),
        content=item.get("content") if "content" in item else None,
        tool_call_id=item.get("tool_call_id"),
        tool_calls_json=item.get("tool_calls"),
        sequence=sequence,
        created_at=_utc_now(),
    )


def _message_to_state(row: Message) -> dict[str, Any]:
    item: dict[str, Any] = {"role": row.role}
    if row.content is not None or row.role in {"assistant", "tool"}:
        item["content"] = row.content
    if row.tool_calls_json is not None:
        item["tool_calls"] = row.tool_calls_json
    if row.tool_call_id is not None:
        item["tool_call_id"] = row.tool_call_id
    return item


def _messages_from_state(state: dict[str, Any]) -> list[dict[str, Any]]:
    messages = state.get("messages")
    if not isinstance(messages, list):
        return []
    return [dict(item) for item in messages if isinstance(item, dict)]


def _row_messages(session: Session, conversation_id: str) -> list[Message]:
    return list(
        session.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.sequence.asc())
        )
    )


def _state_from_rows(row: Conversation, messages: list[Message]) -> dict[str, Any]:
    message_payload = [_message_to_state(message) for message in messages]
    system_prompt = row.title
    for message in message_payload:
        if message.get("role") == "system" and isinstance(message.get("content"), str):
            system_prompt = str(message["content"])
            break
    return {
        "schema_version": 1,
        "system_prompt": system_prompt,
        "messages": message_payload,
    }


def _message_key(item: dict[str, Any]) -> tuple[Any, ...]:
    return (
        item.get("role"),
        item.get("content") if "content" in item else None,
        item.get("tool_call_id"),
        item.get("tool_calls"),
    )


def _messages_equal(left: list[dict[str, Any]], right: list[dict[str, Any]]) -> bool:
    return len(left) == len(right) and all(
        _message_key(left_item) == _message_key(right_item)
        for left_item, right_item in zip(left, right, strict=True)
    )


def _is_prefix(prefix: list[dict[str, Any]], full: list[dict[str, Any]]) -> bool:
    if len(prefix) > len(full):
        return False
    return all(
        _message_key(prefix_item) == _message_key(full_item)
        for prefix_item, full_item in zip(prefix, full, strict=False)
    )


class MySQLConversationRepository:
    backend_name = "mysql"

    def __init__(
        self,
        config: AppConfig | None = None,
        *,
        session_factory: sessionmaker[Session] | None = None,
    ) -> None:
        self.config = config
        self._session_factory = session_factory

    def _factory(self) -> sessionmaker[Session]:
        if self._session_factory is not None:
            return self._session_factory
        return make_session_factory(self.config, engine=get_engine(self.config))

    def _run(self, fn):
        session = self._factory()()
        try:
            result = fn(session)
            session.commit()
            return result
        except (
            ConversationAlreadyExistsError,
            ConversationConflictError,
            ConversationNotFoundError,
        ):
            session.rollback()
            raise
        except SQLAlchemyError as exc:
            session.rollback()
            raise ConversationStorageUnavailableError("conversation store is unavailable") from exc
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def list_conversations(self) -> list[ConversationSummary]:
        def op(session: Session) -> list[ConversationSummary]:
            rows = session.scalars(
                select(Conversation).order_by(
                    func.coalesce(Conversation.last_active_at, Conversation.updated_at).desc()
                )
            )
            return [_summary(row) for row in rows]

        return self._run(op)

    def create_conversation(self, record: ConversationRecord) -> ConversationRecord:
        def op(session: Session) -> ConversationRecord:
            if session.get(Conversation, record.id) is not None:
                raise ConversationAlreadyExistsError(f"conversation already exists: {record.id}")
            created_at = _parse_datetime(record.created_at) or _utc_now()
            updated_at = _parse_datetime(record.updated_at) or created_at
            row = Conversation(
                id=record.id,
                title=record.title,
                status=record.status,
                created_at=created_at,
                updated_at=updated_at,
                last_active_at=_parse_datetime(record.last_active_at),
                revision=record.revision,
            )
            session.add(row)
            session.flush()
            self._sync_messages(session, record.id, record.session_state or {"messages": []})
            session.flush()
            return self._record_from_row(session, row)

        return self._run(op)

    def get_conversation(self, conversation_id: str) -> ConversationRecord:
        safe_id = _validate_id(conversation_id)

        def op(session: Session) -> ConversationRecord:
            row = session.get(Conversation, safe_id)
            if row is None:
                raise ConversationNotFoundError(f"conversation not found: {conversation_id}")
            return self._record_from_row(session, row)

        return self._run(op)

    def rename_conversation(
        self, conversation_id: str, title: str, expected_revision: int
    ) -> ConversationRecord:
        return self.save_session_state(
            conversation_id,
            expected_revision,
            self.get_conversation(conversation_id).session_state or {"messages": []},
            title=title,
            updated_at=_iso(_utc_now()),
        )

    def save_session_state(
        self,
        conversation_id: str,
        expected_revision: int,
        state: dict[str, Any],
        *,
        title: str | None = None,
        status: str | None = None,
        updated_at: str | None = None,
        last_active_at: str | None = None,
        runtime_state: dict[str, Any] | None = None,
    ) -> ConversationRecord:
        safe_id = _validate_id(conversation_id)

        def op(session: Session) -> ConversationRecord:
            statement: Select[tuple[Conversation]] = (
                select(Conversation).where(Conversation.id == safe_id).with_for_update()
            )
            row = session.scalars(statement).one_or_none()
            if row is None:
                raise ConversationNotFoundError(f"conversation not found: {conversation_id}")
            if row.revision != expected_revision:
                raise ConversationConflictError("conversation revision conflict")

            self._sync_messages(session, safe_id, state)
            if title is not None:
                row.title = title.strip() or row.title
            if status is not None:
                row.status = status
            row.updated_at = _parse_datetime(updated_at) or _utc_now()
            if last_active_at is not None:
                row.last_active_at = _parse_datetime(last_active_at)
            row.revision += 1
            session.flush()
            return self._record_from_row(session, row)

        return self._run(op)

    def delete_conversation(self, conversation_id: str) -> bool:
        safe_id = _validate_id(conversation_id)

        def op(session: Session) -> bool:
            row = session.get(Conversation, safe_id)
            if row is None:
                return False
            session.delete(row)
            return True

        return self._run(op)

    def conversation_exists(self, conversation_id: str) -> bool:
        safe_id = _validate_id(conversation_id)

        def op(session: Session) -> bool:
            return session.get(Conversation, safe_id) is not None

        return self._run(op)

    def _record_from_row(self, session: Session, row: Conversation) -> ConversationRecord:
        messages = _row_messages(session, row.id)
        summary = _summary(row)
        return ConversationRecord(
            **asdict(summary),
            session_state=_state_from_rows(row, messages),
            runtime_state={},
        )

    def _sync_messages(self, session: Session, conversation_id: str, state: dict[str, Any]) -> None:
        incoming = _messages_from_state(state)
        existing_rows = _row_messages(session, conversation_id)
        existing = [_message_to_state(row) for row in existing_rows]

        if _messages_equal(existing, incoming):
            return

        if _is_prefix(existing, incoming):
            for sequence, item in enumerate(incoming[len(existing) :], start=len(existing)):
                session.add(_message_from_state(conversation_id, sequence, item))
            return

        session.execute(delete(Message).where(Message.conversation_id == conversation_id))
        session.flush()
        for sequence, item in enumerate(incoming):
            session.add(_message_from_state(conversation_id, sequence, item))
