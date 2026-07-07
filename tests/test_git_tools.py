import importlib
import subprocess
from types import SimpleNamespace

from coding_tools import git_diff, git_status

git_tools_module = importlib.import_module("coding_tools.git_tools")
safety_module = importlib.import_module("coding_tools.safety")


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


def create_repository(monkeypatch, tmp_path):
    repo = tmp_path
    monkeypatch.setattr(safety_module, "PROJECT_ROOT", repo)
    run_git(repo, "init", "-b", "main")
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=repo,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=repo,
        check=True,
    )
    run_git(repo, "config", "commit.gpgsign", "false")
    tracked = repo / "tracked.txt"
    tracked.write_text("before\n", encoding="utf-8")
    run_git(repo, "add", "tracked.txt")
    run_git(repo, "commit", "--no-gpg-sign", "-m", "initial")
    return tracked


def test_git_status_returns_current_repository_status(monkeypatch, tmp_path):
    tracked = create_repository(monkeypatch, tmp_path)
    tracked.write_text("after\n", encoding="utf-8")

    result = git_status()

    assert "tracked.txt" in result
    assert "M" in result


def test_git_diff_sees_worktree_changes(monkeypatch, tmp_path):
    tracked = create_repository(monkeypatch, tmp_path)
    tracked.write_text("after\n", encoding="utf-8")

    result = git_diff()

    assert "-before" in result
    assert "+after" in result


def test_git_diff_can_be_limited_to_a_safe_path(monkeypatch, tmp_path):
    tracked = create_repository(monkeypatch, tmp_path)
    tracked.write_text("after\n", encoding="utf-8")

    result = git_diff("tracked.txt")

    assert "tracked.txt" in result
    assert "+after" in result


def test_git_diff_rejects_parent_directory_escape(monkeypatch, tmp_path):
    create_repository(monkeypatch, tmp_path)

    result = git_diff("../outside.txt")

    assert result.startswith("错误:")
    assert "路径超出工作区" in result


def test_git_diff_rejects_sensitive_git_metadata(monkeypatch, tmp_path):
    create_repository(monkeypatch, tmp_path)

    result = git_diff(".git/config")

    assert result.startswith("错误:")
    assert "禁止访问敏感路径" in result


def test_git_diff_truncates_long_output(monkeypatch, tmp_path):
    tracked = create_repository(monkeypatch, tmp_path)
    tracked.write_text("x" * 1000 + "\n", encoding="utf-8")
    monkeypatch.setattr(git_tools_module, "MAX_DIFF_CHARS", 120)

    result = git_diff()

    assert len(result) <= 120
    assert result.endswith("[diff 内容已截断]")


def test_git_subprocess_is_always_shell_false(monkeypatch, tmp_path):
    monkeypatch.setattr(safety_module, "PROJECT_ROOT", tmp_path)
    calls = []

    def fake_run(arguments, **kwargs):
        calls.append((arguments, kwargs))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(git_tools_module.subprocess, "run", fake_run)

    assert git_status() == "工作区干净。"
    assert calls[0][0][-2:] == ["status", "--short"]
    assert calls[0][1]["shell"] is False
