"""Read-only Git inspection tools."""

from __future__ import annotations

import subprocess

from .safety import resolve_workspace_path, workspace_root

MAX_DIFF_CHARS = 12000
GIT_TIMEOUT_SECONDS = 20
TRUNCATION_NOTICE = "\n[diff 内容已截断]"


def _run_git(arguments: list[str]) -> tuple[int, str, str]:
    try:
        completed = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", *arguments],
            cwd=workspace_root(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=GIT_TIMEOUT_SECONDS,
            shell=False,
            check=False,
        )
        return completed.returncode, completed.stdout, completed.stderr
    except subprocess.TimeoutExpired:
        return -1, "", f"Git 命令执行超时（{GIT_TIMEOUT_SECONDS} 秒）"
    except Exception as exc:
        return -1, "", f"{type(exc).__name__}: {exc}"


def _truncate_diff(content: str) -> str:
    if len(content) <= MAX_DIFF_CHARS:
        return content
    keep = max(0, MAX_DIFF_CHARS - len(TRUNCATION_NOTICE))
    return content[:keep] + TRUNCATION_NOTICE


def git_status() -> str:
    """只读查看当前 Git 工作区的简短状态。"""
    exit_code, stdout, stderr = _run_git(["status", "--short"])
    if exit_code != 0:
        return f"错误: git status 失败（exit_code={exit_code}）: {stderr.strip()}"
    return stdout.rstrip() or "工作区干净。"


def git_diff(path: str | None = None) -> str:
    """只读查看相对 HEAD 的代码差异，可选限制为工作区内路径。"""
    arguments = [
        "--literal-pathspecs",
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "HEAD",
        "--",
    ]
    try:
        if path is not None:
            target = resolve_workspace_path(path)
            relative_path = target.relative_to(workspace_root()).as_posix() or "."
            arguments.append(relative_path)
    except Exception as exc:
        return f"错误: {exc}"

    exit_code, stdout, stderr = _run_git(arguments)
    if exit_code != 0:
        return f"错误: git diff 失败（exit_code={exit_code}）: {stderr.strip()}"
    return _truncate_diff(stdout.rstrip()) or "没有检测到代码差异。"
