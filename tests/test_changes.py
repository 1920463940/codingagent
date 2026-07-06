import copy
import importlib
from types import SimpleNamespace

import pytest

from agent import Agent, PYTEST_FAILURE_HINT
from changes import ChangeTracker, FileChange
from coding_tools import bash, edit_file, write_file
from session import AgentSession
from tools import ToolRegistry

safety_module = importlib.import_module("coding_tools.safety")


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


def make_session(responses):
    registry = ToolRegistry()
    for tool in (write_file, edit_file, bash):
        registry.register(tool)
    return AgentSession(
        Agent(
            FakeLLM(responses),
            registry,
            "system",
            approval_callback=lambda name, args: True,
        )
    )


def configure_workspace(monkeypatch, tmp_path):
    monkeypatch.setattr(safety_module, "PROJECT_ROOT", tmp_path)


def test_edit_file_records_original_content(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    target = tmp_path / "example.py"
    target.write_text("value = 1\n", encoding="utf-8")
    session = make_session(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "edit_file",
                        '{"path":"example.py","old":"1","new":"2"}',
                    )
                ],
            ),
            answer("done"),
        ]
    )

    session.ask("edit")

    change = session.change_tracker.last_changes[0]
    assert change.path == "example.py"
    assert change.existed is True
    assert change.original_content == "value = 1\n"
    assert target.read_text(encoding="utf-8") == "value = 2\n"


def test_write_file_records_created_file(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    session = make_session(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "write_file",
                        '{"path":"new.py","content":"print(1)\\n"}',
                    )
                ],
            ),
            answer("done"),
        ]
    )

    session.ask("create")

    change = session.change_tracker.last_changes[0]
    assert change.path == "new.py"
    assert change.existed is False
    assert change.original_content is None


def test_changes_lists_paths_without_file_contents(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    target = tmp_path / "secret.py"
    target.write_text("private original content\n", encoding="utf-8")
    session = make_session(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "edit_file",
                        '{"path":"secret.py","old":"private","new":"public"}',
                    )
                ],
            ),
            answer("done"),
        ]
    )
    session.ask("edit")

    result = session.describe_changes()

    assert "修改: secret.py" in result
    assert "private original content" not in result


def test_rollback_restores_existing_file(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    target = tmp_path / "example.py"
    target.write_text("before\n", encoding="utf-8")
    session = make_session(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "edit_file",
                        '{"path":"example.py","old":"before","new":"after"}',
                    )
                ],
            ),
            answer("done"),
        ]
    )
    session.ask("edit")

    result = session.rollback()

    assert target.read_text(encoding="utf-8") == "before\n"
    assert "example.py" in result
    assert session.change_tracker.has_changes is False


def test_rollback_deletes_file_created_by_agent(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    target = tmp_path / "created.py"
    session = make_session(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "write_file",
                        '{"path":"created.py","content":"created\\n"}',
                    )
                ],
            ),
            answer("done"),
        ]
    )
    session.ask("create")
    assert target.exists()

    session.rollback()

    assert not target.exists()


def test_multiple_writes_restore_first_original_content(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    target = tmp_path / "example.py"
    target.write_text("first\n", encoding="utf-8")
    session = make_session(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "edit_file",
                        '{"path":"example.py","old":"first","new":"second"}',
                    )
                ],
            ),
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "2",
                        "edit_file",
                        '{"path":"example.py","old":"second","new":"third"}',
                    )
                ],
            ),
            answer("done"),
        ]
    )

    session.ask("edit twice")
    assert target.read_text(encoding="utf-8") == "third\n"
    assert len(session.change_tracker.last_changes) == 1

    session.rollback()

    assert target.read_text(encoding="utf-8") == "first\n"


def test_rollback_without_changes_has_clear_message():
    session = make_session([answer("unused")])

    assert session.rollback() == "当前会话没有可回滚的修改记录。"


def test_change_record_rejects_parent_directory_escape(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    tracker = ChangeTracker()
    tracker.begin_task()

    with pytest.raises(ValueError, match="路径超出工作区"):
        tracker.record_before("../outside.py")


def test_rollback_revalidates_recorded_path(monkeypatch, tmp_path):
    configure_workspace(monkeypatch, tmp_path)
    outside = tmp_path.parent / "outside.py"
    outside.write_text("outside\n", encoding="utf-8")
    tracker = ChangeTracker()
    tracker._last["../outside.py"] = FileChange(
        path="../outside.py",
        existed=True,
        original_content="should not be written\n",
    )

    result = tracker.rollback()

    assert "回滚失败" in result
    assert "路径超出工作区" in result
    assert outside.read_text(encoding="utf-8") == "outside\n"
    assert tracker.has_changes is True


def test_failed_pytest_tool_result_contains_recovery_hint():
    class FailingTools:
        def to_schemas(self):
            return []

        def invoke(self, name, args):
            return "exit_code: 1\nstdout:\nFAILED\nstderr:\n"

    llm = FakeLLM(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "bash",
                        '{"command":"python -m pytest tests -q"}',
                    )
                ],
            ),
            answer("tests failed"),
        ]
    )

    Agent(llm, FailingTools(), "system").run("test")

    tool_result = llm.calls[1]["messages"][-1]["content"]
    assert PYTEST_FAILURE_HINT in tool_result
    assert "继续修复" in tool_result
    assert "/changes" in tool_result
    assert "/rollback" in tool_result
