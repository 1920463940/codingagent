"""Text file reader tool."""

from __future__ import annotations

from .safety import resolve_workspace_path


def read_file(path: str, max_chars: int = 12000) -> str:
    """读取工作区内 UTF-8 文本文件。"""
    try:
        target = resolve_workspace_path(path, allow_root=False)
        if not target.exists():
            return f"错误: 文件不存在: {path}"
        if not target.is_file():
            return f"错误: 不是文件: {path}"
        if max_chars < 1:
            return "错误: max_chars 必须大于 0"
        content = target.read_text(encoding="utf-8", errors="replace")
        if len(content) > max_chars:
            return content[:max_chars] + "\n[内容已截断]"
        return content
    except Exception as exc:
        return f"错误: {exc}"

