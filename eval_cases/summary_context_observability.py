"""Eval: summary context compression remains observable through CLI helpers."""

from __future__ import annotations

from eval_cases.common import (
    EvalResult,
    assistant_answer,
    ensure,
    make_eval_session,
    run_eval_case,
)


CASE_NAME = "summary_context_observability"


def run_case() -> EvalResult:
    def body(steps: list[str]) -> None:
        session = make_eval_session([assistant_answer("已根据最近上下文回答。")], max_tokens=160)
        session.messages.extend(
            [
                {
                    "role": "user",
                    "content": "历史任务: 修复 workspace_bug_demo/calculator.py " + ("word " * 120),
                },
                {
                    "role": "assistant",
                    "content": "历史回答: 已读取文件并准备修改 " + ("token " * 120),
                },
                {
                    "role": "user",
                    "content": "另一个历史问题 " + ("context " * 120),
                },
            ]
        )

        session.ask("请继续刚才的任务")
        overview = session.describe_context()
        detail = session.describe_context_detail()
        steps.append("context compression generated observable summary")

        ensure("是否存在 summary message: 是" in overview, "/context 未显示 summary 存在")
        ensure("最近一次上下文裁剪详情" in detail, "/context-detail 未显示裁剪详情")
        ensure("是否生成 summary message: 是" in detail, "裁剪详情未记录 summary 生成")
        ensure("summary message 是否被保留: 是" in detail, "裁剪详情未记录 summary 保留")
        ensure("tool_call 链是否完整: 是" in detail, "裁剪详情显示 tool_call 链异常")
        ensure("请继续刚才的任务" in session.describe_trace(), "trace 未记录最新任务")
        ensure("# 任务报告" in session.generate_report(), "report 不可用")

    return run_eval_case(CASE_NAME, body)
