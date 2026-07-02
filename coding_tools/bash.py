"""Strictly allowlisted Python verification command tool."""

from __future__ import annotations

import shlex
import subprocess
import sys
from pathlib import Path

from .safety import resolve_workspace_path, workspace_root

SHELL_METACHARACTERS = {"|", "&", ";", ">", "<", "`", "\n", "\r"}
PYTEST_FLAGS = {
    "-q",
    "-v",
    "-x",
    "--disable-warnings",
    "--tb=short",
    "--tb=long",
    "--tb=line",
    "--tb=no",
}


def _validate_relative_target(value: str, *, require_python: bool = False) -> None:
    path_part = value.split("::", 1)[0]
    if not path_part:
        raise ValueError("测试路径不能为空")
    target = resolve_workspace_path(path_part, allow_root=False)
    if require_python and target.suffix.casefold() != ".py":
        raise ValueError("py_compile 只允许 .py 文件")


def _validated_argv(command: str) -> list[str]:
    if not command.strip():
        raise ValueError("命令不能为空")
    if any(character in command for character in SHELL_METACHARACTERS):
        raise ValueError("命令包含禁止的 shell 字符")

    argv = shlex.split(command, posix=True)
    if len(argv) < 3 or argv[0].casefold() not in {"python", "python.exe"} or argv[1] != "-m":
        raise ValueError("仅允许 python -m pytest 或 python -m py_compile")

    module = argv[2]
    arguments = argv[3:]
    if module == "pytest":
        for argument in arguments:
            if argument.startswith("-"):
                if argument not in PYTEST_FLAGS and not argument.startswith("--maxfail="):
                    raise ValueError(f"不允许的 pytest 参数: {argument}")
            else:
                _validate_relative_target(argument)
    elif module == "py_compile":
        if not arguments:
            raise ValueError("py_compile 至少需要一个文件")
        for argument in arguments:
            if argument.startswith("-"):
                raise ValueError(f"不允许的 py_compile 参数: {argument}")
            _validate_relative_target(argument, require_python=True)
    else:
        raise ValueError("仅允许 pytest 或 py_compile 模块")

    return [sys.executable, "-m", module, *arguments]


def bash(command: str, timeout: int = 20) -> str:
    """在严格白名单下运行 Python 测试或语法检查命令。"""
    try:
        if timeout < 1 or timeout > 120:
            return "错误: timeout 必须在 1 到 120 秒之间"
        argv = _validated_argv(command)
        completed = subprocess.run(
            argv,
            cwd=workspace_root(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            shell=False,
            check=False,
        )
        return (
            f"exit code: {completed.returncode}\n"
            f"stdout:\n{completed.stdout}\n"
            f"stderr:\n{completed.stderr}"
        )
    except subprocess.TimeoutExpired:
        return f"错误: 命令执行超时（{timeout} 秒）"
    except Exception as exc:
        return f"错误: {exc}"

