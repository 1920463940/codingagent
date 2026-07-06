"""Sliding-window context management with atomic tool-call chains."""

from __future__ import annotations

from collections import Counter
from typing import Any


def _message_role(message: Any) -> str | None:
    if isinstance(message, dict):
        return message.get("role")
    return getattr(message, "role", None) or "assistant"


def _assistant_tool_call_ids(message: Any) -> list[str]:
    tool_calls = (
        message.get("tool_calls")
        if isinstance(message, dict)
        else getattr(message, "tool_calls", None)
    )
    if not tool_calls:
        return []

    call_ids: list[str] = []
    for tool_call in tool_calls:
        call_id = (
            tool_call.get("id")
            if isinstance(tool_call, dict)
            else getattr(tool_call, "id", None)
        )
        call_ids.append(call_id or "")
    return call_ids


def _tool_result_id(message: Any) -> str:
    if isinstance(message, dict):
        return message.get("tool_call_id") or ""
    return getattr(message, "tool_call_id", None) or ""


def _message_groups(messages: list[Any]) -> list[list[Any]]:
    """Return valid atomic groups, dropping orphaned or incomplete tool chains."""
    groups: list[list[Any]] = []
    index = 0

    while index < len(messages):
        message = messages[index]
        role = _message_role(message)

        if role == "system":
            index += 1
            continue
        if role == "tool":
            # Orphaned tool results are not valid without their assistant call.
            index += 1
            continue

        call_ids = _assistant_tool_call_ids(message) if role == "assistant" else []
        if not call_ids:
            groups.append([message])
            index += 1
            continue

        tool_results: list[Any] = []
        next_index = index + 1
        while (
            next_index < len(messages)
            and _message_role(messages[next_index]) == "tool"
        ):
            tool_results.append(messages[next_index])
            next_index += 1

        result_ids = [_tool_result_id(result) for result in tool_results]
        is_complete = (
            all(call_ids)
            and len(set(call_ids)) == len(call_ids)
            and Counter(result_ids) == Counter(call_ids)
        )
        if is_complete:
            groups.append([message, *tool_results])

        # Incomplete assistant calls and all adjacent tool results are dropped.
        index = next_index

    return groups


class ContextManager:
    def __init__(self, max_messages: int = 20) -> None:
        if max_messages < 2:
            raise ValueError("max_messages 必须至少为 2，以保留 system 和最新 user")
        self.max_messages = max_messages

    def compress(self, messages: list[Any]) -> list[Any]:
        system_message = next(
            (message for message in messages if _message_role(message) == "system"),
            None,
        )
        groups = _message_groups(messages)
        remaining = self.max_messages - (1 if system_message is not None else 0)
        selected_reversed: list[list[Any]] = []

        for group in reversed(groups):
            if len(group) > remaining:
                break
            selected_reversed.append(group)
            remaining -= len(group)

        selected = [
            message
            for group in reversed(selected_reversed)
            for message in group
        ]
        if system_message is None:
            return selected
        return [system_message, *selected]

