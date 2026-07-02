"""Text file writer tool."""

from __future__ import annotations

from .safety import display_path, resolve_workspace_path


def write_file(path: str, content: str) -> str:
    """在工作区内写入 UTF-8 文本文件。"""
    try:
        target = resolve_workspace_path(path, allow_root=False)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"已写入: {display_path(target)}"
    except Exception as exc:
        return f"错误: {exc}"

