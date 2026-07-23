"""JSON-to-MySQL conversation migration helpers."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any

from coding_agent.repositories.conversation_repository import (
    ConversationConflictError,
    ConversationMigrationError,
    ConversationRecord,
    ConversationRepository,
)
from coding_agent.repositories.json_conversation_repository import JsonConversationRepository
from web.backend.conversation_store import ConversationStore


@dataclass(slots=True)
class MigrationStats:
    scanned: int = 0
    imported: int = 0
    skipped: int = 0
    conflicted: int = 0
    failed: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "scanned": self.scanned,
            "imported": self.imported,
            "skipped": self.skipped,
            "conflicted": self.conflicted,
            "failed": self.failed,
        }


def normalized_conversation_payload(record: ConversationRecord) -> dict[str, Any]:
    state = record.session_state or {}
    messages = state.get("messages") if isinstance(state, dict) else []
    return {
        "id": record.id,
        "title": record.title,
        "status": record.status,
        "messages": messages if isinstance(messages, list) else [],
    }


def conversation_fingerprint(record: ConversationRecord) -> str:
    payload = normalized_conversation_payload(record)
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def migrate_conversations_from_json(
    *,
    source_data_dir: str | Path,
    target_repository: ConversationRepository,
    dry_run: bool = False,
    limit: int | None = None,
) -> MigrationStats:
    source_root = Path(source_data_dir)
    if limit is not None and limit < 0:
        raise ConversationMigrationError("limit must be zero or greater")
    if not source_root.exists() or not source_root.is_dir():
        raise ConversationMigrationError(f"data directory does not exist: {source_root}")

    source = JsonConversationRepository(ConversationStore(source_root))
    stats = MigrationStats()
    summaries = source.list_conversations()
    stats.failed += len(source.store.load_errors)
    if limit is not None:
        summaries = summaries[:limit]

    for summary in summaries:
        stats.scanned += 1
        try:
            record = source.get_conversation(summary.id)
            if not record.session_state:
                stats.failed += 1
                continue
            if target_repository.conversation_exists(record.id):
                existing = target_repository.get_conversation(record.id)
                if conversation_fingerprint(existing) == conversation_fingerprint(record):
                    stats.skipped += 1
                else:
                    stats.conflicted += 1
                continue
            if not dry_run:
                target_repository.create_conversation(
                    ConversationRecord(
                        id=record.id,
                        title=record.title,
                        status=record.status,
                        created_at=record.created_at,
                        updated_at=record.updated_at,
                        last_active_at=record.last_active_at,
                        revision=0,
                        legacy_snapshot=False,
                        session_state=record.session_state,
                        runtime_state={},
                    )
                )
            stats.imported += 1
        except ConversationConflictError:
            stats.conflicted += 1
        except Exception:
            stats.failed += 1

    return stats
