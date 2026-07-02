import importlib

from coding_tools import bash, edit_file, list_dir, read_file, write_file

bash_module = importlib.import_module("coding_tools.bash")
safety_module = importlib.import_module("coding_tools.safety")


def configure_workspace(monkeypatch, tmp_path):
    monkeypatch.setattr(safety_module, "PROJECT_ROOT", tmp_path)
    monkeypatch.chdir(tmp_path)


def test_file_tools(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    assert write_file("src/a.txt", "hello hello") == "已写入: src/a.txt"
    assert list_dir(".") == "src/"
    assert read_file("src/a.txt", 7).endswith("[内容已截断]")
    assert edit_file("src/a.txt", "hello", "hi") == "已修改: src/a.txt，替换 2 处"
    assert read_file("src/a.txt") == "hi hi"


def test_file_tools_reject_escape_and_sensitive_paths(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    assert "错误:" in read_file("../secret.txt")
    assert "错误:" in write_file(".env", "secret")
    assert "错误:" in list_dir(str(tmp_path))


def test_symlink_escape_is_rejected(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    outside = tmp_path.parent / "outside-agent-test"
    outside.mkdir(exist_ok=True)
    link = tmp_path / "link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        return
    assert "错误:" in write_file("link/escape.txt", "no")


def test_bash_allowlist(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    (tmp_path / "ok.py").write_text("x = 1\n", encoding="utf-8")
    result = bash("python -m py_compile ok.py")
    assert "exit_code: 0" in result
    assert "错误:" in bash("python -c \"print(1)\"")
    assert "错误:" in bash("python -m pytest tests | whoami")
    assert "错误:" in bash("python -m pytest tests && whoami")
    assert "错误:" in bash("python -m pytest $HOME")
    assert "错误:" in bash("python -m pytest ..")
    assert "错误:" in bash("python -m pytest -p no:cacheprovider")


def test_sensitive_cache_paths_are_rejected(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    assert "错误:" in write_file("__pycache__/x.py", "x = 1")
    assert "错误:" in write_file(".pytest_cache/state", "secret")


def test_bash_timeout(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)

    def expire(*args, **kwargs):
        raise bash_module.subprocess.TimeoutExpired(cmd="python", timeout=1)

    monkeypatch.setattr(bash_module.subprocess, "run", expire)
    assert "超时" in bash("python -m pytest", timeout=1)
