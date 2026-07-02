"""Exact text replacement tool."""

from __future__ import annotations

from .safety import display_path, resolve_workspace_path


def edit_file(path: str, old: str, new: str) -> str:
    """替换工作区文本文件中所有完全匹配的片段。"""
    try:
        target = resolve_workspace_path(path, allow_root=False)
        if not target.exists():
            return f"错误: 文件不存在: {path}"
        if not target.is_file():
            return f"错误: 不是文件: {path}"
        if not old:
            return "错误: old 不能为空"
        content = target.read_text(encoding="utf-8", errors="replace")
        count = content.count(old)
        if count == 0:
            return f"错误: 找不到待替换内容: {old}"
        target.write_text(content.replace(old, new), encoding="utf-8")
        return f"已修改: {display_path(target)}，替换 {count} 处"
    except Exception as exc:
        return f"错误: {exc}"

