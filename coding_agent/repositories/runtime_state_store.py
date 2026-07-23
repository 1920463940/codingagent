"""JSON sidecar for runtime-only Web conversation state."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from coding_agent.repositories.conversation_repository import ConversationMigrationError
from web.backend.conversation_store import sanitize_for_persistence

RUNTIME_SCHEMA_VERSION = 1
RUNTIME_KEYS = frozenset(
    {
        "display_messages",
        "selected_skills",
        "terminal_outputs",
        "last_error",
        "final_answer",
        "trace_text",
        "report_text",
        "changes_text",
        "context_overview",
        "context_detail",
        "tool_outputs",
        "has_changes",
    }
)
FORBIDDEN_RUNTIME_KEYS = frozenset({"messages", "session_state", "summary", "system_prompt"})


class RuntimeStateStore:
    """Persist runtime state that has not been migrated to MySQL."""

    def __init__(self, data_root: str | Path) -> None:
        self.data_root = Path(data_root)
        self.runtime_dir = self.data_root / "runtime"
        self._ensure_root()

    def _ensure_root(self) -> None:
        if self.data_root.exists() and self.data_root.is_symlink():
            raise ConversationMigrationError(f"runtime data root is a symlink: {self.data_root}")
        if self.runtime_dir.exists() and self.runtime_dir.is_symlink():
            raise ConversationMigrationError(f"runtime directory is a symlink: {self.runtime_dir}")
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        root = self.data_root.resolve()
        runtime = self.runtime_dir.resolve()
        runtime.relative_to(root)
        self.data_root = root
        self.runtime_dir = runtime

    def _validate_id(self, conversation_id: str) -> str:
        parsed = str(uuid.UUID(str(conversation_id)))
        if parsed != str(conversation_id):
            raise ConversationMigrationError(f"invalid conversation id: {conversation_id}")
        return parsed

    def _path_for(self, conversation_id: str) -> Path:
        safe_id = self._validate_id(conversation_id)
        path = (self.runtime_dir / f"{safe_id}.json").resolve()
        path.relative_to(self.runtime_dir)
        return path

    def load(self, conversation_id: str) -> dict[str, Any]:
        path = self._path_for(conversation_id)
        if not path.exists():
            return {}
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ConversationMigrationError(f"runtime sidecar must be an object: {path}")
        runtime = payload.get("runtime_state") or {}
        if not isinstance(runtime, dict):
            raise ConversationMigrationError(f"runtime_state must be an object: {path}")
        forbidden = FORBIDDEN_RUNTIME_KEYS.intersection(runtime)
        if forbidden:
            raise ConversationMigrationError(
                f"runtime sidecar contains forbidden keys: {', '.join(sorted(forbidden))}"
            )
        return {key: runtime[key] for key in runtime if key in RUNTIME_KEYS}

    def save(self, conversation_id: str, runtime_state: dict[str, Any]) -> None:
        forbidden = FORBIDDEN_RUNTIME_KEYS.intersection(runtime_state)
        if forbidden:
            raise ConversationMigrationError(
                f"runtime sidecar contains forbidden keys: {', '.join(sorted(forbidden))}"
            )
        path = self._path_for(conversation_id)
        runtime = {
            key: sanitize_for_persistence(value)
            for key, value in runtime_state.items()
            if key in RUNTIME_KEYS
        }
        payload = {
            "schema_version": RUNTIME_SCHEMA_VERSION,
            "conversation_id": conversation_id,
            "runtime_state": runtime,
        }
        temp_path = (self.runtime_dir / f".{conversation_id}.{uuid.uuid4().hex}.tmp").resolve()
        temp_path.relative_to(self.runtime_dir)
        temp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temp_path.replace(path)

    def delete(self, conversation_id: str) -> bool:
        path = self._path_for(conversation_id)
        try:
            path.unlink()
            return True
        except FileNotFoundError:
            return False
