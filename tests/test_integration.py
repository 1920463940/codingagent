from __future__ import annotations

from types import SimpleNamespace
import importlib

from agent import Agent
from coding_tools import bash, edit_file, list_dir, read_file, write_file
from tools import ToolRegistry

safety_module = importlib.import_module("coding_tools.safety")


def call(call_id: str, name: str, arguments: str):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


class ScriptedLLM:
    def __init__(self):
        self.responses = iter(
            [
                SimpleNamespace(
                    tool_calls=[call("1", "list_dir", '{"path":"workspace_bug_demo"}')]
                ),
                SimpleNamespace(
                    tool_calls=[
                        call(
                            "2",
                            "read_file",
                            '{"path":"workspace_bug_demo/test_calculator.py","max_chars":12000}',
                        ),
                        call(
                            "3",
                            "read_file",
                            '{"path":"workspace_bug_demo/calculator.py","max_chars":12000}',
                        ),
                    ]
                ),
                SimpleNamespace(
                    tool_calls=[
                        call(
                            "4",
                            "edit_file",
                            '{"path":"workspace_bug_demo/calculator.py",'
                            '"old":"return a - b","new":"return a + b"}',
                        )
                    ]
                ),
                SimpleNamespace(
                    tool_calls=[
                        call(
                            "5",
                            "bash",
                            '{"command":"python -m pytest workspace_bug_demo -v","timeout":20}',
                        )
                    ]
                ),
                SimpleNamespace(content="已修复加法逻辑，2 项测试全部通过。", tool_calls=[]),
            ]
        )

    def chat(self, **kwargs):
        return next(self.responses)


def test_scripted_agent_repairs_demo(monkeypatch, tmp_path):
    workspace = tmp_path / "agent-workspace"
    demo = workspace / "workspace_bug_demo"
    demo.mkdir(parents=True)
    (demo / "calculator.py").write_text(
        "def add(a, b):\n    return a - b\n\n\ndef divide(a, b):\n    return a / b\n",
        encoding="utf-8",
    )
    (demo / "test_calculator.py").write_text(
        "from calculator import add, divide\n\n"
        "def test_add():\n    assert add(3, 5) == 8\n\n"
        "def test_divide():\n    assert divide(10, 2) == 5\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(safety_module, "PROJECT_ROOT", workspace)

    registry = ToolRegistry()
    for tool in (list_dir, read_file, write_file, edit_file, bash):
        registry.register(tool)

    result = Agent(
        ScriptedLLM(),
        registry,
        "system",
        approval_callback=lambda name, args: True,
    ).run("修复演示项目")
    assert result == "已修复加法逻辑，2 项测试全部通过。"
    assert "return a + b" in (demo / "calculator.py").read_text(encoding="utf-8")
