"""Single-file unified-diff patch tool."""

from __future__ import annotations

from dataclasses import dataclass

from .safety import display_path, resolve_workspace_path, workspace_root

MAX_PATCH_CHARS = 20000
UNSUPPORTED_MARKERS = (
    "GIT binary patch",
    "Binary files ",
    "rename from ",
    "rename to ",
    "deleted file mode ",
    "new file mode ",
)


@dataclass(frozen=True)
class Hunk:
    old_lines: tuple[str, ...]
    new_lines: tuple[str, ...]
    added: int
    removed: int


def apply_patch(path: str, patch: str) -> str:
    """Apply a safe single-file unified-diff style text patch."""
    try:
        target = resolve_workspace_path(path, allow_root=False)
        relative_path = display_path(target)
        if not target.exists():
            return f"错误: 文件不存在: {path}"
        if not target.is_file():
            return f"错误: 不是文件: {path}"
        if not patch:
            return "错误: patch 不能为空"
        if len(patch) > MAX_PATCH_CHARS:
            return f"错误: patch 过长，最大允许 {MAX_PATCH_CHARS} 字符"
        if "\x00" in patch:
            return "错误: patch 不是有效文本"
        if any(marker in patch for marker in UNSUPPORTED_MARKERS):
            return "错误: 不支持 rename/delete/binary patch"

        _validate_patch_targets(patch, target)
        hunks = _parse_hunks(patch)
        if not hunks:
            return "错误: patch 中没有可应用的 hunk"

        original = target.read_text(encoding="utf-8")
        if "\x00" in original:
            return "错误: 不支持二进制文件"
        original_lines = original.splitlines(keepends=True)
        new_lines = _apply_hunks(original_lines, hunks)
        if new_lines == original_lines:
            return f"错误: patch 未产生任何修改: {relative_path}"

        target.write_text("".join(new_lines), encoding="utf-8")
        added = sum(hunk.added for hunk in hunks)
        removed = sum(hunk.removed for hunk in hunks)
        return (
            f"已应用补丁: {relative_path}，hunks={len(hunks)}，新增 {added} 行，删除 {removed} 行"
        )
    except UnicodeDecodeError:
        return "错误: 文件不是有效 UTF-8 文本"
    except Exception as exc:
        return f"错误: {exc}"


def _validate_patch_targets(patch: str, target) -> None:
    header_paths: list[str] = []
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            parts = line.split()
            if len(parts) >= 4:
                header_paths.append(_normalize_patch_path(parts[2]))
                header_paths.append(_normalize_patch_path(parts[3]))
        if line.startswith(("--- ", "+++ ")):
            raw_path = line[4:].strip().split("\t", 1)[0].split(" ", 1)[0]
            if raw_path == "/dev/null":
                raise ValueError("不支持创建或删除文件")
            header_paths.append(_normalize_patch_path(raw_path))

    if not header_paths:
        return

    resolved_headers = {
        resolve_workspace_path(header_path, allow_root=False) for header_path in header_paths
    }
    if len(resolved_headers) != 1 or next(iter(resolved_headers)) != target:
        expected = target.relative_to(workspace_root()).as_posix()
        actual = ", ".join(sorted(header_paths))
        raise ValueError(f"patch 目标路径与参数 path 不一致: path={expected}, patch={actual}")


def _normalize_patch_path(raw_path: str) -> str:
    normalized = raw_path.replace("\\", "/")
    if normalized.startswith(("a/", "b/")):
        normalized = normalized[2:]
    if not normalized:
        raise ValueError("patch 文件路径不能为空")
    return normalized


def _parse_hunks(patch: str) -> list[Hunk]:
    lines = patch.splitlines(keepends=True)
    hunks: list[Hunk] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line.startswith("@@"):
            index += 1
            continue

        index += 1
        old_lines: list[str] = []
        new_lines: list[str] = []
        added = 0
        removed = 0
        while index < len(lines) and not lines[index].startswith("@@"):
            patch_line = lines[index]
            if patch_line.startswith(("--- ", "+++ ", "diff --git ")):
                break
            if patch_line.startswith("\\ No newline at end of file"):
                index += 1
                continue
            if not patch_line:
                raise ValueError("patch hunk 包含无效空行")

            marker = patch_line[0]
            content = patch_line[1:]
            if marker == " ":
                old_lines.append(content)
                new_lines.append(content)
            elif marker == "-":
                old_lines.append(content)
                removed += 1
            elif marker == "+":
                new_lines.append(content)
                added += 1
            else:
                raise ValueError(f"patch hunk 行格式无效: {patch_line.rstrip()}")
            index += 1

        if not old_lines:
            raise ValueError("hunk 缺少上下文或待删除内容，无法安全定位")
        if added == 0 and removed == 0:
            raise ValueError("hunk 没有修改内容")
        hunks.append(
            Hunk(
                old_lines=tuple(old_lines),
                new_lines=tuple(new_lines),
                added=added,
                removed=removed,
            )
        )
    return hunks


def _apply_hunks(lines: list[str], hunks: list[Hunk]) -> list[str]:
    current = list(lines)
    for hunk in hunks:
        positions = _find_matches(current, hunk.old_lines)
        if not positions:
            raise ValueError("hunk 上下文不匹配，补丁未应用")
        if len(positions) > 1:
            raise ValueError("hunk 上下文匹配不唯一，补丁未应用")
        start = positions[0]
        end = start + len(hunk.old_lines)
        current[start:end] = list(hunk.new_lines)
    return current


def _find_matches(lines: list[str], pattern: tuple[str, ...]) -> list[int]:
    if len(pattern) > len(lines):
        return []
    matches: list[int] = []
    width = len(pattern)
    for index in range(0, len(lines) - width + 1):
        if tuple(lines[index : index + width]) == pattern:
            matches.append(index)
    return matches
