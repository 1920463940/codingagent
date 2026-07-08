"""Eval: rejected write tool does not mutate files."""

from __future__ import annotations

from pathlib import Path

from eval_cases.common import (
    EvalResult,
    assistant_tool_calls,
    ensure,
    make_eval_session,
    run_eval_case,
    tool_call,
)


CASE_NAME = "write_rejected_continue"


def run_case() -> EvalResult:
    def body(steps: list[str]) -> None:
        target = Path("notes.txt")
        original = "original\n"
        target.write_text(original, encoding="utf-8")
        session = make_eval_session(
            [
                assistant_tool_calls(
                    tool_call("1", "write_file", {"path": "notes.txt", "content": "changed\n"})
                )
            ],
            approval_callback=lambda _name, _args: False,
        )

        result = session.ask("尝试写入，但用户拒绝")
        steps.append("write was rejected")

        ensure(target.read_text(encoding="utf-8") == original, "用户拒绝后文件不应变化")
        ensure("已取消修改" in result or "未获用户批准" in result, "结果没有说明写入取消")
        ensure(session.change_tracker.has_changes is False, "拒绝写入不应产生修改记录")

    return run_eval_case(CASE_NAME, body)

