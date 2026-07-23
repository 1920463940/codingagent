"""JSON-backed conversation repository adapter."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from coding_agent.repositories.conversation_repository import (
    ConversationConflictError,
    ConversationNotFoundError,
    ConversationRecord,
    ConversationSummary,
)
from web.backend.conversation_store import ConversationStore, ConversationStoreError


def _summary_from_record(record: dict[str, Any]) -> ConversationSummary:
    return ConversationSummary(
        id=str(record["id"]),
        title=str(record.get("title") or "New conversation"),
        status=str(record.get("status") or "idle"),
        created_at=str(record.get("created_at") or ""),
        updated_at=str(record.get("updated_at") or record.get("created_at") or ""),
        last_active_at=record.get("last_active_at"),
        revision=int(record.get("revision") or 0),
        legacy_snapshot=bool(record.get("legacy_snapshot")),
    )


def _record_from_dict(record: dict[str, Any]) -> ConversationRecord:
    runtime_state = {
        key: value
        for key, value in record.items()
        if key
        not in {
            "schema_version",
            "id",
            "title",
            "status",
            "created_at",
            "updated_at",
            "last_active_at",
            "revision",
            "session_state",
            "legacy_snapshot",
        }
    }
    summary = _summary_from_record(record)
    return ConversationRecord(
        **asdict(summary),
        session_state=record.get("session_state"),
        runtime_state=runtime_state,
    )


def _dict_from_record(record: ConversationRecord) -> dict[str, Any]:
    payload = {
        "schema_version": 1,
        "id": record.id,
        "title": record.title,
        "status": record.status,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
        "last_active_at": record.last_active_at,
        "revision": record.revision,
        "session_state": record.session_state,
        "legacy_snapshot": record.legacy_snapshot,
    }
    payload.update(record.runtime_state)
    return payload


class JsonConversationRepository:
    backend_name = "json"

    def __init__(self, store: ConversationStore) -> None:
        self.store = store

    def list_conversations(self) -> list[ConversationSummary]:
        return [_summary_from_record(record) for record in self.store.list_records()]

    def create_conversation(self, record: ConversationRecord) -> ConversationRecord:
        if self.conversation_exists(record.id):
            raise ConversationConflictError(f"conversation already exists: {record.id}")
        self.store.save(_dict_from_record(record))
        return self.get_conversation(record.id)

    def get_conversation(self, conversation_id: str) -> ConversationRecord:
        try:
            return _record_from_dict(self.store.load(conversation_id))
        except (FileNotFoundError, ConversationStoreError) as exc:
            message = str(exc)
            if "corrupt" in message or "invalid" in message or "escapes" in message:
                raise
            raise ConversationNotFoundError(f"conversation not found: {conversation_id}") from exc

    def rename_conversation(
        self, conversation_id: str, title: str, expected_revision: int
    ) -> ConversationRecord:
        record = self.get_conversation(conversation_id)
        if record.revision != expected_revision:
            raise ConversationConflictError("conversation revision conflict")
        record.title = title.strip() or record.title
        record.revision += 1
        self.store.save(_dict_from_record(record))
        return self.get_conversation(conversation_id)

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
        record = self.get_conversation(conversation_id)
        if record.revision != expected_revision:
            raise ConversationConflictError("conversation revision conflict")
        record.session_state = state
        if title is not None:
            record.title = title
        if status is not None:
            record.status = status
        if updated_at is not None:
            record.updated_at = updated_at
        if last_active_at is not None:
            record.last_active_at = last_active_at
        if runtime_state is not None:
            record.runtime_state = dict(runtime_state)
        record.revision += 1
        self.store.save(_dict_from_record(record))
        return self.get_conversation(conversation_id)

    def delete_conversation(self, conversation_id: str) -> bool:
        return self.store.delete(conversation_id)

    def conversation_exists(self, conversation_id: str) -> bool:
        try:
            self.store.load(conversation_id)
            return True
        except Exception:
            return False
