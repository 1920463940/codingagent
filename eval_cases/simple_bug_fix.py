"""Eval: read, edit, test, and summarize a simple bug fix."""

from __future__ import annotations

from eval_cases.common import (
    EvalResult,
    assistant_answer,
    assistant_tool_calls,
    ensure,
    make_eval_session,
    run_eval_case,
    tool_call,
)


CASE_NAME = "simple_bug_fix"


def run_case() -> EvalResult:
    def body(steps: list[str]) -> None:
        demo = "workspace_bug_demo"
        from pathlib import Path

        root = Path.cwd()
        project = root / demo
        project.mkdir()
        calculator = project / "calculator.py"
        calculator.write_text(
            "def add(a, b):\n    return a - b\n\n\ndef divide(a, b):\n    return a / b\n",
            encoding="utf-8",
        )
        (project / "test_calculator.py").write_text(
            "from calculator import add, divide\n\n"
            "def test_add():\n    assert add(3, 5) == 8\n\n"
            "def test_divide():\n    assert divide(10, 2) == 5\n",
            encoding="utf-8",
        )
        session = make_eval_session(
            [
                assistant_tool_calls(tool_call("1", "list_dir", {"path": demo})),
                assistant_tool_calls(
                    tool_call(
                        "2", "read_file", {"path": f"{demo}/calculator.py", "max_chars": 12000}
                    ),
                    tool_call(
                        "3", "read_file", {"path": f"{demo}/test_calculator.py", "max_chars": 12000}
                    ),
                ),
                assistant_tool_calls(
                    tool_call(
                        "4",
                        "edit_file",
                        {
                            "path": f"{demo}/calculator.py",
                            "old": "return a - b",
                            "new": "return a + b",
                        },
                    )
                ),
                assistant_tool_calls(
                    tool_call(
                        "5", "bash", {"command": f"python -m pytest {demo} -q", "timeout": 20}
                    )
                ),
                assistant_answer("已修复 add，并通过测试。"),
            ]
        )

        result = session.ask("修复 calculator bug")
        steps.append("agent completed simple bug fix")

        ensure("已修复" in result, "最终回答没有说明修复完成")
        ensure("return a + b" in calculator.read_text(encoding="utf-8"), "calculator.py 未被修复")
        ensure("工具结果 bash [ok]" in session.describe_trace(), "trace 未记录 pytest 工具结果")
        ensure("## 执行过程" in session.generate_report(), "report 未生成执行过程")

    return run_eval_case(CASE_NAME, body)
