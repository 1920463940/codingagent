"""Simple message-count based context compression."""

from __future__ import annotations

from typing import Any


class ContextManager:
    def __init__(self, max_messages: int = 20) -> None:
        if max_messages < 1:
            raise ValueError("max_messages 必须至少为 1")
        self.max_messages = max_messages

    def compress(self, messages: list[Any]) -> list[Any]:
        if len(messages) <= self.max_messages:
            return list(messages)

        if messages and isinstance(messages[0], dict) and messages[0].get("role") == "system":
            if self.max_messages == 1:
                return [messages[0]]
            return [messages[0], *messages[-(self.max_messages - 1) :]]
        return list(messages[-self.max_messages :])

