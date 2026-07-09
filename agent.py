"""The tool-calling agent loop."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from changes import ChangeTracker
from trace import TaskTrace

ApprovalCallback = Callable[[str, dict[str, Any]], bool]
APPROVAL_REQUIRED_TOOLS = frozenset({"write_file", "edit_file", "apply_patch"})
PYTEST_FAILURE_HINT = (
    "提示: pytest 未通过。你可以继续修复，或使用 /changes 查看最近修改、"
    "使用 /rollback 手动回滚。"
)


class Agent:
    def __init__(
        self,
        llm: Any,
        tools: Any,
        system_prompt: str,
        approval_callback: ApprovalCallback | None = None,
    ) -> None:
        self.llm = llm
        self.tools = tools
        self.system_prompt = system_prompt
        self.approval_callback = approval_callback

    def _invoke_tool(
        self,
        tool_name: str,
        args: dict[str, Any],
        change_tracker: ChangeTracker | None = None,
        trace: TaskTrace | None = None,
    ) -> tuple[str, str | None]:
        if tool_name not in APPROVAL_REQUIRED_TOOLS:
            result = self.tools.invoke(tool_name, args)
            failed_pytest = self._is_failed_pytest(tool_name, args, result)
            if failed_pytest:
                result = f"{result}\n{PYTEST_FAILURE_HINT}"
            if trace is not None:
                trace.record_tool_result(
                    tool_name,
                    result,
                    status="pytest_failed" if failed_pytest else "ok",
                )
            return result, None

        if self.approval_callback is None:
            if trace is not None:
                trace.record_approval(tool_name, False, "missing approval callback")
                trace.record_tool_result(tool_name, "工具未执行。", status="canceled")
            return (
                f"未配置用户确认机制，已取消 {tool_name}，工具未执行。",
                f"{tool_name} 未获用户批准，未执行写入。",
            )

        try:
            approved = bool(self.approval_callback(tool_name, args))
        except Exception as exc:
            if trace is not None:
                trace.record_approval(tool_name, False, f"{type(exc).__name__}: {exc}")
                trace.record_tool_result(tool_name, "确认失败，工具未执行。", status="canceled")
            return (
                (
                    f"用户确认失败，已取消 {tool_name}，工具未执行。"
                    f"原因: {type(exc).__name__}: {exc}"
                ),
                f"{tool_name} 未获用户批准，未执行写入。",
            )

        if trace is not None:
            trace.record_approval(tool_name, approved)

        if not approved:
            if trace is not None:
                trace.record_tool_result(tool_name, "用户拒绝，工具未执行。", status="canceled")
            return (
                f"用户拒绝执行 {tool_name}，修改已取消，工具未执行。",
                f"{tool_name} 未获用户批准，未执行写入。",
            )

        if change_tracker is not None:
            try:
                path = args.get("path")
                if not isinstance(path, str):
                    raise ValueError("path 必须是字符串")
                change_tracker.record_before(path)
            except Exception as exc:
                if trace is not None:
                    trace.record_tool_result(
                        tool_name,
                        f"无法记录原始文件状态: {exc}",
                        status="failed",
                    )
                return (
                    f"无法安全记录 {tool_name} 的原始文件状态，工具未执行: {exc}",
                    f"{tool_name} 无法记录原始状态，未执行写入。",
                )

        result = self.tools.invoke(tool_name, args)
        if trace is not None:
            trace.record_tool_result(
                tool_name,
                result,
                status="failed" if result.lstrip().startswith("错误:") else "ok",
            )
        return f"用户已确认执行 {tool_name}。\n工具结果: {result}", None

    @staticmethod
    def _is_failed_pytest(
        tool_name: str,
        args: dict[str, Any],
        result: str,
    ) -> bool:
        if tool_name != "bash":
            return False
        command = args.get("command")
        if not isinstance(command, str):
            return False
        normalized = " ".join(command.strip().casefold().split())
        is_pytest = normalized.startswith(("python -m pytest", "python.exe -m pytest"))
        return is_pytest and not result.lstrip().startswith("exit_code: 0")

    def run_messages(
        self,
        messages: list[Any],
        max_iterations: int = 15,
        change_tracker: ChangeTracker | None = None,
        trace: TaskTrace | None = None,
    ) -> str:
        """Run the agent loop against an existing mutable message history."""
        any_pytest_passed = False
        for iteration in range(max_iterations):
            if trace is not None:
                trace.record_llm_iteration(iteration + 1)
            msg = self.llm.chat(messages=messages, tools=self.tools.to_schemas())
            tool_calls = getattr(msg, "tool_calls", None)
            if not tool_calls:
                content = getattr(msg, "content", None) or ""
                messages.append({"role": "assistant", "content": content})
                if trace is not None:
                    trace.record_final_answer(content)
                return content

            messages.append(msg)
            stop_reasons: list[str] = []
            for tool_call in tool_calls:
                tool_name = tool_call.function.name
                try:
                    args = json.loads(tool_call.function.arguments)
                    if not isinstance(args, dict):
                        raise ValueError("工具参数必须是 JSON 对象")
                    if trace is not None:
                        trace.record_tool_call(tool_name, args)
                    result, stop_reason = self._invoke_tool(
                        tool_name,
                        args,
                        change_tracker=change_tracker,
                        trace=trace,
                    )
                    if tool_name == "bash" and result.lstrip().startswith("exit_code: 0"):
                        command = args.get("command")
                        if isinstance(command, str):
                            normalized = " ".join(command.strip().casefold().split())
                            if normalized.startswith(("python -m pytest", "python.exe -m pytest")):
                                any_pytest_passed = True
                    if stop_reason:
                        stop_reasons.append(stop_reason)
                except (json.JSONDecodeError, ValueError) as exc:
                    result = f"工具参数无效: {exc}"
                    if trace is not None:
                        trace.record_tool_result(tool_name, result, status="failed")

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": result,
                    }
                )

            if stop_reasons:
                unique_reasons = "；".join(dict.fromkeys(stop_reasons))
                cancellation = f"已取消修改：{unique_reasons}"
                messages.append({"role": "assistant", "content": cancellation})
                if trace is not None:
                    trace.record_final_answer(cancellation)
                return cancellation

        fallback = (
            "任务已执行，测试通过，但未生成模型总结"
            if any_pytest_passed
            else "达到最大迭代次数，Agent 未能完成任务"
        )
        messages.append({"role": "assistant", "content": fallback})
        if trace is not None:
            trace.record_final_answer(fallback)
        return fallback

    def run(self, user_message: str, max_iterations: int = 15) -> str:
        messages: list[Any] = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_message},
        ]
        return self.run_messages(messages, max_iterations=max_iterations)

