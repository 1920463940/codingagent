"""Eval: failed patch leaves no partial state, then a valid patch recovers."""

from __future__ import annotations

from pathlib import Path

from eval_cases.common import (
    EvalResult,
    assistant_answer,
    assistant_tool_calls,
    ensure,
    make_eval_session,
    make_patch,
    run_eval_case,
    tool_call,
)


CASE_NAME = "patch_fail_recover"


def run_case() -> EvalResult:
    def body(steps: list[str]) -> None:
        target = Path("example.py")
        target.write_text("value = 1\n", encoding="utf-8")
        bad_patch = make_patch("example.py", "-missing\n", "+BROKEN = True\n")
        good_patch = make_patch("example.py", "-value = 1\n", "+value = 2\n")
        session = make_eval_session(
            [
                assistant_tool_calls(
                    tool_call("1", "apply_patch", {"path": "example.py", "patch": bad_patch})
                ),
                assistant_tool_calls(
                    tool_call("2", "apply_patch", {"path": "example.py", "patch": good_patch})
                ),
                assistant_answer("补丁失败后已恢复并完成修改。"),
            ]
        )

        result = session.ask("用 patch 修改 example.py")
        content = target.read_text(encoding="utf-8")
        steps.append("bad patch failed, good patch recovered")

        ensure("value = 2" in content, "有效 patch 未生效")
        ensure("BROKEN" not in content, "失败 patch 留下了半成品")
        ensure("example.py" in session.describe_changes(), "/changes 未记录 apply_patch 修改")
        ensure("完成修改" in result, "最终回答未完成")

    return run_eval_case(CASE_NAME, body)
