"""Memory helpers for short demos and JSON-backed long-term memory."""

from __future__ import annotations

import json
import hashlib
import math
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class MemoryStoreError(RuntimeError):
    """Raised when the persistent memory store cannot be safely loaded."""


class Memory:
    def __init__(self) -> None:
        self.items: list[str] = []

    def add(self, text: str) -> None:
        if text:
            self.items.append(text)

    def search(self, query: str, limit: int = 5) -> list[str]:
        if limit <= 0:
            return []
        if not query:
            return self.items[-limit:]
        normalized = query.casefold()
        return [item for item in self.items if normalized in item.casefold()][:limit]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Return cosine similarity for two vectors."""
    if not a or not b:
        return 0.0
    if len(a) != len(b):
        raise ValueError("向量长度不一致，无法计算 cosine similarity")
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


class EmbeddingProvider:
    """Offline embedding provider interface."""

    model_id = "base"

    def embed(self, text: str) -> list[float]:
        raise NotImplementedError


class HashEmbeddingProvider(EmbeddingProvider):
    """Stable offline hash embedding for tests and classroom demos."""

    def __init__(self, model_id: str = "hash-v1", dimension: int = 64) -> None:
        if dimension <= 0:
            raise ValueError("dimension 必须大于 0")
        self.model_id = model_id
        self.dimension = dimension

    def embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimension
        for token in self._tokens(text):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimension
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[index] += sign
        return vector

    def _tokens(self, text: str) -> list[str]:
        normalized = str(text).casefold()
        tokens: list[str] = []
        semantic_patterns = {
            "addition": ("add", "addition", "plus", "sum", "加法", "相加", "求和"),
            "subtraction": ("subtract", "minus", "减法", "相减"),
            "function": ("function", "func", "函数", "方法"),
            "bug": ("bug", "error", "wrong", "issue", "问题", "错误", "故障"),
            "fix": ("fix", "repair", "resolve", "修复", "修改", "解决"),
            "test": ("test", "pytest", "测试"),
            "calculator": ("calculator", "calc", "计算器"),
        }
        for canonical, aliases in semantic_patterns.items():
            if any(alias in normalized for alias in aliases):
                tokens.append(canonical)
        tokens.extend(re.findall(r"[a-z0-9_]+", normalized))
        tokens.extend(re.findall(r"[\u4e00-\u9fff]{2,}", normalized))
        return tokens


SENSITIVE_KEYS = (
    "api_key",
    "apikey",
    "token",
    "access_token",
    "secret",
    "password",
    "authorization",
    "OPENAI_API_KEY",
    "CNB_TOKEN",
)

_SENSITIVE_KEY_PATTERN = "|".join(re.escape(key) for key in SENSITIVE_KEYS)
_QUOTED_SENSITIVE_RE = re.compile(
    r"(?i)([\"']?\b(?:"
    + _SENSITIVE_KEY_PATTERN
    + r")\b[\"']?\s*[:=]\s*)([\"'])(.*?)(\2)"
)
_UNQUOTED_SENSITIVE_RE = re.compile(
    r"(?i)([\"']?\b(?:"
    + _SENSITIVE_KEY_PATTERN
    + r")\b[\"']?\s*[:=]\s*)([^\s,;}]+)"
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def redact_sensitive_text(text: str) -> str:
    """Redact known secret-like fields from a text snippet."""

    def replace_quoted(match: re.Match[str]) -> str:
        return f"{match.group(1)}{match.group(2)}<redacted>{match.group(4)}"

    def replace_unquoted(match: re.Match[str]) -> str:
        return f"{match.group(1)}<redacted>"

    redacted = _QUOTED_SENSITIVE_RE.sub(replace_quoted, text)
    return _UNQUOTED_SENSITIVE_RE.sub(replace_unquoted, redacted)


class LongTermMemory:
    """JSON-backed manual long-term memory.

    The store is intentionally simple and explicit: callers decide when to
    add/list/search/delete memories. It never injects records into prompts.
    """

    def __init__(
        self,
        path: str | Path = ".memory/memories.json",
        max_text_chars: int = 1200,
    ) -> None:
        self.path = Path(path)
        self.max_text_chars = max_text_chars
        self._ensure_store()

    def add_memory(self, text: str, tags: list[str] | None = None) -> dict[str, Any]:
        clean_text = self._sanitize_text(text)
        records = self._load()
        now = _utc_now()
        record = {
            "id": f"mem_{uuid.uuid4().hex[:8]}",
            "text": clean_text,
            "tags": list(tags or []),
            "created_at": now,
            "updated_at": now,
        }
        records.append(record)
        self._save(records)
        return dict(record)

    def list_memories(self) -> list[dict[str, Any]]:
        return [dict(record) for record in self._load()]

    def search_memory(self, keyword: str) -> list[dict[str, Any]]:
        records = self._load()
        if not keyword:
            return [dict(record) for record in records]
        normalized = keyword.casefold()
        matches = []
        for record in records:
            haystack = " ".join(
                [
                    str(record.get("text", "")),
                    " ".join(str(tag) for tag in record.get("tags", [])),
                ]
            ).casefold()
            if normalized in haystack:
                matches.append(dict(record))
        return matches

    def delete_memory(self, memory_id: str) -> bool:
        records = self._load()
        remaining = [record for record in records if record.get("id") != memory_id]
        if len(remaining) == len(records):
            return False
        self._save(remaining)
        return True

    def clear_memories(self) -> int:
        records = self._load()
        count = len(records)
        self._save([])
        return count

    def _sanitize_text(self, text: str) -> str:
        sanitized = redact_sensitive_text(str(text))
        if len(sanitized) > self.max_text_chars:
            return sanitized[: self.max_text_chars] + "...[已截断]"
        return sanitized

    def _ensure_store(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self._write_json([])
            return
        self._load()

    def _load(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self._ensure_store()
            return []
        except json.JSONDecodeError as exc:
            raise MemoryStoreError(f"长期记忆 JSON 文件损坏: {self.path}: {exc}") from exc
        if not isinstance(data, list):
            raise MemoryStoreError(f"长期记忆 JSON 格式错误: {self.path} 应为列表")
        for index, item in enumerate(data):
            if not isinstance(item, dict):
                raise MemoryStoreError(
                    f"长期记忆 JSON 格式错误: 第 {index + 1} 条记录不是对象"
                )
        return data

    def _save(self, records: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._write_json(records)

    def _write_json(self, records: list[dict[str, Any]]) -> None:
        temp_path = self.path.with_name(f".{self.path.name}.{uuid.uuid4().hex}.tmp")
        temp_path.write_text(
            json.dumps(records, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temp_path.replace(self.path)


class VectorMemory(LongTermMemory):
    """JSON-backed long-term memory with offline semantic search."""

    def __init__(
        self,
        path: str | Path = ".memory/memories.json",
        max_text_chars: int = 1200,
        embedding_provider: EmbeddingProvider | None = None,
    ) -> None:
        self.embedding_provider = embedding_provider or HashEmbeddingProvider()
        super().__init__(path=path, max_text_chars=max_text_chars)

    def add_memory(self, text: str, tags: list[str] | None = None) -> dict[str, Any]:
        clean_text = self._sanitize_text(text)
        records = self._load()
        now = _utc_now()
        record = {
            "id": f"mem_{uuid.uuid4().hex[:8]}",
            "text": clean_text,
            "tags": list(tags or []),
            "embedding": self.embedding_provider.embed(clean_text),
            "embedding_model": self.embedding_provider.model_id,
            "created_at": now,
            "updated_at": now,
        }
        records.append(record)
        self._save(records)
        return dict(record)

    def semantic_search(self, query: str, top_k: int = 5) -> list[dict[str, Any]]:
        if top_k <= 0 or not query:
            return []
        query_embedding = self.embedding_provider.embed(query)
        scored: list[dict[str, Any]] = []
        for record in self._load():
            embedding = record.get("embedding")
            if not self._is_valid_embedding(embedding):
                embedding = self.embedding_provider.embed(str(record.get("text", "")))
            try:
                similarity = cosine_similarity(query_embedding, list(embedding))
            except ValueError:
                similarity = 0.0
            result = dict(record)
            result["similarity"] = similarity
            scored.append(result)
        scored.sort(key=lambda item: item.get("similarity", 0.0), reverse=True)
        return scored[:top_k]

    def _is_valid_embedding(self, value: Any) -> bool:
        return (
            isinstance(value, list)
            and len(value) == self.embedding_provider.dimension
            and all(isinstance(item, int | float) for item in value)
        )
