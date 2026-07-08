"""Shared helpers for offline eval cases."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Iterator

from agent import Agent
from coding_tools import (
    apply_patch,
    bash,
    edit_file,
    git_diff,
    git_status,
    list_dir,
    read_file,
    write_file,
)
from context import ContextManager
from session import AgentSession
from tools import ToolRegistry

import coding_tools.safety as safety


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EVAL_TMP_ROOT = PROJECT_ROOT / ".eval_tmp"


@dataclass
class EvalResult:
    name: str
    passed: bool
    reason: str = ""
    steps: list[str] = field(default_factory=list)


def pass_result(name: str, steps: list[str] | None = None) -> EvalResult:
    return EvalResult(name=name, passed=True, steps=steps or [])


def fail_result(name: str, reason: str, steps: list[str] | None = None) -> EvalResult:
    return EvalResult(name=name, passed=False, reason=reason, steps=steps or [])


def ensure(condition: bool, reason: str) -> None:
    if not condition:
        raise AssertionError(reason)


def tool_call(call_id: str, name: str, arguments: dict[str, Any] | str) -> Any:
    if not isinstance(arguments, str):
        arguments = json.dumps(arguments, ensure_ascii=False)
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def assistant_tool_calls(*calls: Any) -> Any:
    return SimpleNamespace(content=None, tool_calls=list(calls))


def assistant_answer(content: str) -> Any:
    return SimpleNamespace(content=content, tool_calls=[])


class ScriptedLLM:
    """Return scripted assistant messages without calling a real LLM."""

    def __init__(self, responses: list[Any]) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []
        self.index = 0

    def chat(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self.index >= len(self.responses):
            raise RuntimeError("ScriptedLLM 没有更多预设响应")
        response = self.responses[self.index]
        self.index += 1
        return response


def make_eval_session(
    responses: list[Any],
    approval_callback: Callable[[str, dict[str, Any]], bool] | None = None,
    max_tokens: int = 8000,
) -> AgentSession:
    registry = ToolRegistry()
    for tool in (
        list_dir,
        read_file,
        write_file,
        edit_file,
        apply_patch,
        bash,
        git_status,
        git_diff,
    ):
        registry.register(tool)
    if approval_callback is None:
        approval_callback = lambda _name, _args: True
    return AgentSession(
        Agent(
            ScriptedLLM(responses),
            registry,
            "system",
            approval_callback=approval_callback,
        ),
        context_manager=ContextManager(max_tokens=max_tokens),
    )


@contextmanager
def isolated_workspace(name: str) -> Iterator[Path]:
    EVAL_TMP_ROOT.mkdir(exist_ok=True)
    workspace = EVAL_TMP_ROOT / name
    if workspace.exists():
        shutil.rmtree(workspace)
    workspace.mkdir(parents=True)
    old_root = safety.PROJECT_ROOT
    old_cwd = Path.cwd()
    safety.PROJECT_ROOT = workspace
    os.chdir(workspace)
    try:
        yield workspace
    finally:
        os.chdir(old_cwd)
        safety.PROJECT_ROOT = old_root
        shutil.rmtree(workspace, ignore_errors=True)


def run_git(root: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *arguments],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )


def init_git_repo(root: Path) -> None:
    run_git(root, "init", "-b", "main")
    run_git(root, "config", "user.name", "Eval User")
    run_git(root, "config", "user.email", "eval@example.com")
    run_git(root, "config", "commit.gpgsign", "false")


def make_patch(path: str, old: str, new: str) -> str:
    return f"--- a/{path}\n+++ b/{path}\n@@\n{old}{new}"


def run_eval_case(name: str, body: Callable[[list[str]], None]) -> EvalResult:
    steps: list[str] = []
    try:
        with isolated_workspace(name):
            body(steps)
        return pass_result(name, steps)
    except Exception as exc:
        return fail_result(name, f"{type(exc).__name__}: {exc}", steps)
