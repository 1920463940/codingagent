"""The tool-calling agent loop."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

ApprovalCallback = Callable[[str, dict[str, Any]], bool]
APPROVAL_REQUIRED_TOOLS = frozenset({"write_file", "edit_file"})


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
    ) -> tuple[str, bool]:
        if tool_name not in APPROVAL_REQUIRED_TOOLS:
            return self.tools.invoke(tool_name, args), False

        if self.approval_callback is None:
            return (
                f"未配置用户确认机制，已取消 {tool_name}，工具未执行。",
                True,
            )

        try:
            approved = bool(self.approval_callback(tool_name, args))
        except Exception as exc:
            return (
                (
                    f"用户确认失败，已取消 {tool_name}，工具未执行。"
                    f"原因: {type(exc).__name__}: {exc}"
                ),
                True,
            )

        if not approved:
            return (
                f"用户拒绝执行 {tool_name}，修改已取消，工具未执行。",
                True,
            )

        result = self.tools.invoke(tool_name, args)
        return f"用户已确认执行 {tool_name}。\n工具结果: {result}", False

    def run_messages(self, messages: list[Any], max_iterations: int = 10) -> str:
        """Run the agent loop against an existing mutable message history."""
        for _ in range(max_iterations):
            msg = self.llm.chat(messages=messages, tools=self.tools.to_schemas())
            tool_calls = getattr(msg, "tool_calls", None)
            if not tool_calls:
                content = getattr(msg, "content", None) or ""
                messages.append({"role": "assistant", "content": content})
                return content

            messages.append(msg)
            cancelled_tools: list[str] = []
            for tool_call in tool_calls:
                tool_name = tool_call.function.name
                try:
                    args = json.loads(tool_call.function.arguments)
                    if not isinstance(args, dict):
                        raise ValueError("工具参数必须是 JSON 对象")
                    result, cancelled = self._invoke_tool(tool_name, args)
                    if cancelled:
                        cancelled_tools.append(tool_name)
                except (json.JSONDecodeError, ValueError) as exc:
                    result = f"工具参数无效: {exc}"

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": result,
                    }
                )

            if cancelled_tools:
                cancelled_names = "、".join(dict.fromkeys(cancelled_tools))
                cancellation = f"已取消修改：{cancelled_names} 未获用户批准，未执行写入。"
                messages.append({"role": "assistant", "content": cancellation})
                return cancellation

        fallback = "达到最大迭代次数，Agent 未能完成任务"
        messages.append({"role": "assistant", "content": fallback})
        return fallback

    def run(self, user_message: str, max_iterations: int = 10) -> str:
        messages: list[Any] = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_message},
        ]
        return self.run_messages(messages, max_iterations=max_iterations)

