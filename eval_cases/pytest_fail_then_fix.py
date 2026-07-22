"""Eval: pytest failure is observed, then the agent fixes and passes tests."""

from __future__ import annotations

from pathlib import Path

from eval_cases.common import (
    EvalResult,
    assistant_answer,
    assistant_tool_calls,
    ensure,
    make_eval_session,
    run_eval_case,
    tool_call,
)


CASE_NAME = "pytest_fail_then_fix"


def run_case() -> EvalResult:
    def body(steps: list[str]) -> None:
        package = Path("demo")
        package.mkdir()
        calculator = package / "calculator.py"
        calculator.write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
        (package / "test_calculator.py").write_text(
            "from calculator import add\n\ndef test_add():\n    assert add(3, 5) == 8\n",
            encoding="utf-8",
        )
        session = make_eval_session(
            [
                assistant_tool_calls(
                    tool_call(
                        "1",
                        "edit_file",
                        {
                            "path": "demo/calculator.py",
                            "old": "return a - b",
                            "new": "return a + b + 1",
                        },
                    )
                ),
                assistant_tool_calls(
                    tool_call("2", "bash", {"command": "python -m pytest demo -q", "timeout": 20})
                ),
                assistant_tool_calls(
                    tool_call(
                        "3",
                        "edit_file",
                        {
                            "path": "demo/calculator.py",
                            "old": "return a + b + 1",
                            "new": "return a + b",
                        },
                    )
                ),
                assistant_tool_calls(
                    tool_call("4", "bash", {"command": "python -m pytest demo -q", "timeout": 20})
                ),
                assistant_answer("pytest 失败后已继续修复，现在通过。"),
            ]
        )

        session.ask("修复并运行测试")
        steps.append("pytest failed once, then passed")

        ensure("return a + b" in calculator.read_text(encoding="utf-8"), "最终修复内容不正确")
        tool_outputs = "\n".join(
            str(message.get("content", ""))
            for message in session.messages
            if isinstance(message, dict) and message.get("role") == "tool"
        )
        ensure("/rollback" in tool_outputs, "pytest 失败结果没有提示 rollback")
        ensure("exit_code: 0" in tool_outputs, "最终 pytest 未通过")

    return run_eval_case(CASE_NAME, body)
