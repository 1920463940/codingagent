"""Persistent storage for Web UI conversations."""

from __future__ import annotations

import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

from memory import redact_sensitive_text

CONVERSATION_SCHEMA_VERSION = 1
DEFAULT_DATA_ROOT = Path(".web-data")
SENSITIVE_ENV_KEYS = (
    "API_KEY",
    "OPENAI_API_KEY",
    "CNB_TOKEN",
    "TOKEN",
    "ACCESS_TOKEN",
    "SECRET",
    "PASSWORD",
    "AUTHORIZATION",
    "COOKIE",
)
HEADER_SECRET_RE = re.compile(
    r"(?i)([\"']?\b(?:authorization|cookie)\b[\"']?\s*[:=]\s*[\"']?)([^\"'\n,;}\s]+)"
)


class ConversationStoreError(RuntimeError):
    """Raised when conversation storage detects unsafe or invalid data."""


def _utc_id(value: str) -> str:
    try:
        parsed = str(uuid.UUID(str(value)))
    except (TypeError, ValueError) as exc:
        raise ConversationStoreError(f"invalid conversation id: {value}") from exc
    if parsed != str(value):
        raise ConversationStoreError(f"invalid conversation id: {value}")
    return parsed


def _looks_sensitive_env_name(name: str) -> bool:
    upper = name.upper()
    return any(part in upper for part in SENSITIVE_ENV_KEYS)


def redact_persistent_text(value: str) -> str:
    redacted = redact_sensitive_text(str(value))
    redacted = HEADER_SECRET_RE.sub(lambda match: f"{match.group(1)}<redacted>", redacted)
    for name, secret in os.environ.items():
        if not _looks_sensitive_env_name(name):
            continue
        if not secret or len(secret) < 4:
            continue
        redacted = redacted.replace(secret, "<redacted>")
    return redacted


def sanitize_for_persistence(value: Any) -> Any:
    if isinstance(value, str):
        return redact_persistent_text(value)
    if value is None or isinstance(value, int | float | bool):
        return value
    if isinstance(value, list | tuple):
        return [sanitize_for_persistence(item) for item in value]
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            lowered = key_text.casefold()
            if lowered in {"authorization", "cookie"} or any(
                marker in lowered for marker in ("api_key", "apikey", "token", "secret", "password")
            ):
                sanitized[key_text] = "<redacted>"
            else:
                sanitized[key_text] = sanitize_for_persistence(item)
        return sanitized
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        return sanitize_for_persistence(model_dump())
    return redact_persistent_text(str(value))


class ConversationStore:
    """JSON file store rooted at .web-data/conversations."""

    def __init__(self, data_root: str | Path = DEFAULT_DATA_ROOT) -> None:
        self.data_root = Path(data_root)
        self.conversations_dir = self.data_root / "conversations"
        self.load_errors: list[str] = []
        self._ensure_root()

    def _ensure_root(self) -> None:
        if self.data_root.exists() and self.data_root.is_symlink():
            raise ConversationStoreError(f"conversation data root is a symlink: {self.data_root}")
        if self.conversations_dir.exists() and self.conversations_dir.is_symlink():
            raise ConversationStoreError(
                f"conversation directory is a symlink: {self.conversations_dir}"
            )
        self.data_root.mkdir(parents=True, exist_ok=True)
        self.conversations_dir.mkdir(parents=True, exist_ok=True)
        root = self.data_root.resolve()
        conversations = self.conversations_dir.resolve()
        try:
            conversations.relative_to(root)
        except ValueError as exc:
            raise ConversationStoreError(
                f"conversation store escapes data root: {self.conversations_dir}"
            ) from exc
        self.data_root = root
        self.conversations_dir = conversations

    def _path_for(self, conversation_id: str) -> Path:
        safe_id = _utc_id(conversation_id)
        path = (self.conversations_dir / f"{safe_id}.json").resolve()
        try:
            path.relative_to(self.conversations_dir)
        except ValueError as exc:
            raise ConversationStoreError(
                f"conversation path escapes store root: {conversation_id}"
            ) from exc
        return path

    def _read_json(self, path: Path) -> dict[str, Any]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConversationStoreError(f"corrupt conversation JSON: {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise ConversationStoreError(f"conversation JSON must be an object: {path}")
        return data

    def list_records(self) -> list[dict[str, Any]]:
        self.load_errors = []
        records: list[dict[str, Any]] = []
        for path in sorted(self.conversations_dir.glob("*.json")):
            try:
                resolved = path.resolve()
                resolved.relative_to(self.conversations_dir)
                record = self._read_json(resolved)
                records.append(self._normalize_record(record))
            except (OSError, ConversationStoreError, ValueError) as exc:
                self.load_errors.append(str(exc))
        return records

    def load(self, conversation_id: str) -> dict[str, Any]:
        path = self._path_for(conversation_id)
        return self._normalize_record(self._read_json(path))

    def save(self, record: dict[str, Any]) -> None:
        conversation_id = _utc_id(str(record.get("id", "")))
        path = self._path_for(conversation_id)
        if path.exists():
            self._read_json(path)

        payload = sanitize_for_persistence(self._normalize_record(record))
        temp_path = (
            self.conversations_dir / f".{conversation_id}.{uuid.uuid4().hex}.tmp"
        ).resolve()
        try:
            temp_path.relative_to(self.conversations_dir)
        except ValueError as exc:
            raise ConversationStoreError("temporary path escapes store root") from exc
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

    def _normalize_record(self, record: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(record)
        normalized["id"] = _utc_id(str(normalized.get("id", "")))
        normalized.setdefault("schema_version", CONVERSATION_SCHEMA_VERSION)
        normalized.setdefault("title", "New conversation")
        normalized.setdefault("created_at", "")
        normalized.setdefault("updated_at", normalized.get("created_at") or "")
        normalized.setdefault("status", "idle")
        normalized.setdefault("display_messages", [])
        normalized.setdefault("session_state", None)
        normalized.setdefault("selected_skills", [])
        normalized.setdefault("terminal_outputs", [])
        normalized.setdefault("last_error", None)
        normalized.setdefault("final_answer", None)
        normalized.setdefault("summary", "")
        normalized.setdefault("trace_text", "No task trace yet.")
        normalized.setdefault("report_text", "No task report yet.")
        normalized.setdefault("changes_text", "No recent Agent changes.")
        normalized.setdefault("context_overview", "Agent session has not started yet.")
        normalized.setdefault("context_detail", "Agent session has not started yet.")
        normalized.setdefault("tool_outputs", [])
        normalized.setdefault("has_changes", False)
        normalized["legacy_snapshot"] = bool(
            normalized.get("legacy_snapshot") or normalized.get("session_state") is None
        )
        return normalized
