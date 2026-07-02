"""Shared workspace boundary checks."""

from __future__ import annotations

import os
from pathlib import Path

SENSITIVE_PARTS = {".git", ".venv", ".env"}


class UnsafePathError(ValueError):
    pass


def workspace_root() -> Path:
    configured = os.getenv("CODING_AGENT_WORKSPACE")
    return Path(configured or Path.cwd()).resolve()


def resolve_workspace_path(path: str, *, allow_root: bool = True) -> Path:
    raw = Path(path)
    if raw.is_absolute():
        raise UnsafePathError("只允许项目内的相对路径")

    root = workspace_root()
    candidate = (root / raw).resolve(strict=False)
    if not candidate.is_relative_to(root):
        raise UnsafePathError("路径超出工作区")

    relative_parts = candidate.relative_to(root).parts
    if any(part.casefold() in SENSITIVE_PARTS for part in relative_parts):
        raise UnsafePathError("禁止访问敏感路径")
    if not allow_root and candidate == root:
        raise UnsafePathError("必须指定项目内路径")
    return candidate


def display_path(path: Path) -> str:
    return path.relative_to(workspace_root()).as_posix() or "."

