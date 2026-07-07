"""Session-scoped file snapshots for manual Agent rollback."""

from __future__ import annotations

from dataclasses import dataclass

from coding_tools.safety import display_path, resolve_workspace_path


@dataclass(frozen=True)
class FileChange:
    """The state of one file before the first write in an Agent task."""

    path: str
    existed: bool
    original_content: str | None

    @property
    def kind(self) -> str:
        return "modified" if self.existed else "created"


class ChangeTracker:
    """Keep only the most recent completed task's actual file changes."""

    def __init__(self) -> None:
        self._current: dict[str, FileChange] | None = None
        self._last: dict[str, FileChange] = {}
        self._last_task_changes: dict[str, FileChange] = {}

    @property
    def last_changes(self) -> tuple[FileChange, ...]:
        return tuple(self._last.values())

    @property
    def has_changes(self) -> bool:
        return bool(self._last)

    @property
    def last_task_changes(self) -> tuple[FileChange, ...]:
        return tuple(self._last_task_changes.values())

    def begin_task(self) -> None:
        self._current = {}
        self._last_task_changes = {}

    def record_before(self, path: str) -> None:
        """Record one safe path once, immediately before its first write."""
        target = resolve_workspace_path(path, allow_root=False)
        relative_path = display_path(target)
        if self._current is None:
            self.begin_task()
        assert self._current is not None
        if relative_path in self._current:
            return

        if target.exists():
            if not target.is_file():
                raise ValueError(f"不是文件: {path}")
            snapshot = FileChange(
                path=relative_path,
                existed=True,
                original_content=target.read_text(encoding="utf-8"),
            )
        else:
            snapshot = FileChange(
                path=relative_path,
                existed=False,
                original_content=None,
            )
        self._current[relative_path] = snapshot

    def _was_changed(self, snapshot: FileChange) -> bool:
        target = resolve_workspace_path(snapshot.path, allow_root=False)
        if snapshot.existed:
            if not target.exists() or not target.is_file():
                return True
            return target.read_text(encoding="utf-8") != snapshot.original_content
        return target.exists()

    def finish_task(self) -> None:
        """Publish the task only when at least one recorded file changed."""
        if self._current is None:
            return

        changed: dict[str, FileChange] = {}
        for path, snapshot in self._current.items():
            try:
                if self._was_changed(snapshot):
                    changed[path] = snapshot
            except Exception:
                # Preserve the snapshot if the final state cannot be inspected;
                # this keeps a safe rollback route available to the user.
                changed[path] = snapshot

        if changed:
            self._last = changed
        self._last_task_changes = changed
        self._current = None

    def describe(self) -> str:
        if not self._last:
            return "当前会话没有最近修改记录。"
        lines = ["最近一次 Agent 修改："]
        for change in self._last.values():
            label = "新建" if not change.existed else "修改"
            lines.append(f"- {label}: {change.path}")
        return "\n".join(lines)

    def rollback(self) -> str:
        """Restore the last change set using the current workspace safety checks."""
        if not self._last:
            return "当前会话没有可回滚的修改记录。"

        restored: list[str] = []
        failed: list[str] = []
        remaining: dict[str, FileChange] = {}

        for path, snapshot in self._last.items():
            try:
                target = resolve_workspace_path(snapshot.path, allow_root=False)
                if snapshot.existed:
                    if target.exists() and not target.is_file():
                        raise ValueError(f"不是文件: {snapshot.path}")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(snapshot.original_content or "", encoding="utf-8")
                elif target.exists():
                    if not target.is_file():
                        raise ValueError(f"不是文件: {snapshot.path}")
                    target.unlink()
                restored.append(snapshot.path)
            except Exception as exc:
                failed.append(f"{snapshot.path}: {exc}")
                remaining[path] = snapshot

        self._last = remaining
        lines: list[str] = []
        if restored:
            lines.append("已回滚最近一次 Agent 修改：")
            lines.extend(f"- {path}" for path in restored)
        if failed:
            lines.append("以下文件回滚失败，记录已保留：")
            lines.extend(f"- {item}" for item in failed)
        return "\n".join(lines)

    def clear(self) -> None:
        self._current = None
        self._last = {}
        self._last_task_changes = {}
