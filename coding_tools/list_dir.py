"""Directory listing tool."""

from __future__ import annotations

from .safety import SENSITIVE_PARTS, resolve_workspace_path


def list_dir(path: str = ".") -> str:
    """列出工作区内目录内容，每行一个条目。"""
    try:
        target = resolve_workspace_path(path)
        if not target.exists():
            return f"错误: 路径不存在: {path}"
        if not target.is_dir():
            return f"错误: 不是目录: {path}"
        entries = []
        for entry in sorted(target.iterdir(), key=lambda item: item.name.casefold()):
            if entry.name.casefold() in SENSITIVE_PARTS:
                continue
            entries.append(f"{entry.name}/" if entry.is_dir() else entry.name)
        return "\n".join(entries)
    except Exception as exc:
        return f"错误: {exc}"

