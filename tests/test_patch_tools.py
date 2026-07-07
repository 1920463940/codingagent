import copy
import importlib
import json
import subprocess
from types import SimpleNamespace

from agent import Agent
from coding_tools import apply_patch, git_diff
from session import AgentSession
from tools import ToolRegistry

patch_module = importlib.import_module("coding_tools.patch_tools")
safety_module = importlib.import_module("coding_tools.safety")


def configure_workspace(monkeypatch, tmp_path):
    monkeypatch.setattr(safety_module, "PROJECT_ROOT", tmp_path)
    monkeypatch.chdir(tmp_path)


def make_patch(path: str, old: str, new: str) -> str:
    return f"--- a/{path}\n+++ b/{path}\n@@\n{old}{new}"


def tool_call(call_id, name, arguments):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def answer(content):
    return SimpleNamespace(content=content, tool_calls=[])


class FakeLLM:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        return next(self.responses)


def make_session(responses, approved=True):
    registry = ToolRegistry()
    registry.register(apply_patch)
    return AgentSession(
        Agent(
            FakeLLM(responses),
            registry,
            "system",
            approval_callback=lambda name, args: approved,
        )
    )


def test_apply_patch_modifies_text_file(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    target = tmp_path / "example.py"
    target.write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    patch = make_patch(
        "example.py",
        " def add(a, b):\n-    return a - b\n",
        "+    return a + b\n",
    )

    result = apply_patch("example.py", patch)

    assert "已应用补丁: example.py" in result
    assert target.read_text(encoding="utf-8") == "def add(a, b):\n    return a + b\n"


def test_apply_patch_supports_context_based_line_changes(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    target = tmp_path / "notes.txt"
    target.write_text("alpha\nbeta\ngamma\n", encoding="utf-8")
    patch = "--- a/notes.txt\n+++ b/notes.txt\n@@\n alpha\n-beta\n+BETA\n gamma\n"

    apply_patch("notes.txt", patch)

    assert target.read_text(encoding="utf-8") == "alpha\nBETA\ngamma\n"


def test_apply_patch_rejects_context_mismatch_without_modifying_file(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    target = tmp_path / "example.py"
    original = "value = 1\n"
    target.write_text(original, encoding="utf-8")
    patch = make_patch("example.py", "-missing\n", "+value = 2\n")

    result = apply_patch("example.py", patch)

    assert result.startswith("错误:")
    assert "上下文不匹配" in result
    assert target.read_text(encoding="utf-8") == original


def test_apply_patch_rejects_mismatched_patch_target(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    target = tmp_path / "example.py"
    target.write_text("value = 1\n", encoding="utf-8")
    patch = make_patch("other.py", "-value = 1\n", "+value = 2\n")

    result = apply_patch("example.py", patch)

    assert result.startswith("错误:")
    assert "目标路径与参数 path 不一致" in result
    assert target.read_text(encoding="utf-8") == "value = 1\n"


def test_apply_patch_rejects_mismatched_diff_git_target(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    target = tmp_path / "example.py"
    target.write_text("value = 1\n", encoding="utf-8")
    patch = "diff --git a/other.py b/other.py\n@@\n-value = 1\n+value = 2\n"

    result = apply_patch("example.py", patch)

    assert result.startswith("错误:")
    assert "目标路径与参数 path 不一致" in result
    assert target.read_text(encoding="utf-8") == "value = 1\n"


def test_apply_patch_rejects_parent_directory_escape(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)

    result = apply_patch("../outside.py", "@@\n-old\n+new\n")

    assert result.startswith("错误:")
    assert "工作区" in result


def test_apply_patch_rejects_sensitive_paths(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)

    assert apply_patch(".env", "@@\n-old\n+new\n").startswith("错误:")
    assert apply_patch(".git/config", "@@\n-old\n+new\n").startswith("错误:")


def test_apply_patch_rejects_too_long_patch(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    (tmp_path / "example.py").write_text("value = 1\n", encoding="utf-8")
    monkeypatch.setattr(patch_module, "MAX_PATCH_CHARS", 10)

    result = apply_patch("example.py", "x" * 11)

    assert result.startswith("错误:")
    assert "过长" in result


def test_apply_patch_failure_keeps_original_content(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    target = tmp_path / "example.py"
    original = "same\nsame\n"
    target.write_text(original, encoding="utf-8")
    patch = make_patch("example.py", "-same\n", "+changed\n")

    result = apply_patch("example.py", patch)

    assert result.startswith("错误:")
    assert "不唯一" in result
    assert target.read_text(encoding="utf-8") == original


def test_apply_patch_requires_approval_before_execution(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    target = tmp_path / "example.py"
    target.write_text("value = 1\n", encoding="utf-8")
    patch = make_patch("example.py", "-value = 1\n", "+value = 2\n")
    events = []
    session = make_session(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "apply_patch",
                        json.dumps({"path": "example.py", "patch": patch}),
                    )
                ],
            ),
            answer("done"),
        ],
        approved=True,
    )
    session.agent.approval_callback = lambda name, args: events.append(("approval", name)) or True

    session.ask("patch it")

    assert events == [("approval", "apply_patch")]
    assert target.read_text(encoding="utf-8") == "value = 2\n"


def test_apply_patch_no_does_not_execute(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    target = tmp_path / "example.py"
    target.write_text("value = 1\n", encoding="utf-8")
    patch = make_patch("example.py", "-value = 1\n", "+value = 2\n")
    session = make_session(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "apply_patch",
                        json.dumps({"path": "example.py", "patch": patch}),
                    )
                ],
            )
        ],
        approved=False,
    )

    result = session.ask("patch it")

    assert "apply_patch" in result
    assert target.read_text(encoding="utf-8") == "value = 1\n"
    assert session.change_tracker.has_changes is False


def test_changes_and_rollback_track_apply_patch(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    target = tmp_path / "example.py"
    target.write_text("value = 1\n", encoding="utf-8")
    patch = make_patch("example.py", "-value = 1\n", "+value = 2\n")
    session = make_session(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "apply_patch",
                        json.dumps({"path": "example.py", "patch": patch}),
                    )
                ],
            ),
            answer("done"),
        ],
        approved=True,
    )

    session.ask("patch it")

    assert "example.py" in session.describe_changes()
    assert target.read_text(encoding="utf-8") == "value = 2\n"
    session.rollback()
    assert target.read_text(encoding="utf-8") == "value = 1\n"


def run_git(root, *arguments):
    return subprocess.run(
        ["git", *arguments],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )


def test_git_diff_sees_apply_patch_changes(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    run_git(tmp_path, "init", "-b", "main")
    run_git(tmp_path, "config", "user.name", "Test User")
    run_git(tmp_path, "config", "user.email", "test@example.com")
    run_git(tmp_path, "config", "commit.gpgsign", "false")
    target = tmp_path / "tracked.txt"
    target.write_text("before\n", encoding="utf-8")
    run_git(tmp_path, "add", "tracked.txt")
    run_git(tmp_path, "commit", "--no-gpg-sign", "-m", "initial")
    patch = make_patch("tracked.txt", "-before\n", "+after\n")

    apply_patch("tracked.txt", patch)

    result = git_diff("tracked.txt")
    assert "-before" in result
    assert "+after" in result
