"""The tool-calling agent loop."""

from __future__ import annotations

import json
from typing import Any


class Agent:
    def __init__(self, llm: Any, tools: Any, system_prompt: str) -> None:
        self.llm = llm
        self.tools = tools
        self.system_prompt = system_prompt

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
            for tool_call in tool_calls:
                tool_name = tool_call.function.name
                try:
                    args = json.loads(tool_call.function.arguments)
                    if not isinstance(args, dict):
                        raise ValueError("工具参数必须是 JSON 对象")
                    result = self.tools.invoke(tool_name, args)
                except (json.JSONDecodeError, ValueError) as exc:
                    result = f"工具参数无效: {exc}"

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": result,
                    }
                )

        fallback = "达到最大迭代次数，Agent 未能完成任务"
        messages.append({"role": "assistant", "content": fallback})
        return fallback

    def run(self, user_message: str, max_iterations: int = 10) -> str:
        messages: list[Any] = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_message},
        ]
        return self.run_messages(messages, max_iterations=max_iterations)

