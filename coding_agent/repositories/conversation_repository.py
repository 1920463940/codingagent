"""Repository contracts for recoverable Web conversations."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


class ConversationRepositoryError(RuntimeError):
    """Base class for domain-level conversation storage errors."""


class ConversationNotFoundError(ConversationRepositoryError):
    """Raised when a conversation id does not exist."""


class ConversationAlreadyExistsError(ConversationRepositoryError):
    """Raised when creating an existing conversation id."""


class ConversationConflictError(ConversationRepositoryError):
    """Raised when optimistic concurrency or migration fingerprint checks fail."""


class ConversationStorageUnavailableError(ConversationRepositoryError):
    """Raised when the configured durable store is unavailable."""


class ConversationMigrationError(ConversationRepositoryError):
    """Raised for invalid migration inputs."""


@dataclass(slots=True)
class ConversationSummary:
    id: str
    title: str
    status: str
    created_at: str
    updated_at: str
    last_active_at: str | None = None
    revision: int = 0
    legacy_snapshot: bool = False


@dataclass(slots=True)
class ConversationRecord(ConversationSummary):
    session_state: dict[str, Any] | None = None
    runtime_state: dict[str, Any] = field(default_factory=dict)


class ConversationRepository(Protocol):
    backend_name: str

    def list_conversations(self) -> list[ConversationSummary]:
        """Return metadata only. Implementations must not load message chains."""

    def create_conversation(self, record: ConversationRecord) -> ConversationRecord:
        """Create a conversation and its initial messages."""

    def get_conversation(self, conversation_id: str) -> ConversationRecord:
        """Return metadata plus the full AgentSession state."""

    def rename_conversation(
        self, conversation_id: str, title: str, expected_revision: int
    ) -> ConversationRecord:
        """Rename and return the updated record."""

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
        """Persist state and return the record with its new revision."""

    def delete_conversation(self, conversation_id: str) -> bool:
        """Delete a conversation, returning whether a row/file was removed."""

    def conversation_exists(self, conversation_id: str) -> bool:
        """Return True when a conversation id exists."""


def record_to_legacy_dict(record: ConversationRecord) -> dict[str, Any]:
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


def summary_to_legacy_dict(summary: ConversationSummary) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "id": summary.id,
        "title": summary.title,
        "status": summary.status,
        "created_at": summary.created_at,
        "updated_at": summary.updated_at,
        "last_active_at": summary.last_active_at,
        "revision": summary.revision,
        "session_state": None,
        "legacy_snapshot": summary.legacy_snapshot,
    }
