"""Token-budget context management with atomic tool-call chains."""

from __future__ import annotations

from collections import Counter
from typing import Any

DEFAULT_MAX_TOKENS = 8000
DEFAULT_ENCODING = "cl100k_base"


def _message_role(message: Any) -> str | None:
    if isinstance(message, dict):
        return message.get("role")
    return getattr(message, "role", None) or "assistant"


def _message_content(message: Any) -> Any:
    if isinstance(message, dict):
        return message.get("content")
    return getattr(message, "content", None)


def _assistant_tool_calls(message: Any) -> list[Any]:
    tool_calls = (
        message.get("tool_calls")
        if isinstance(message, dict)
        else getattr(message, "tool_calls", None)
    )
    return list(tool_calls or [])


def _assistant_tool_call_ids(message: Any) -> list[str]:
    call_ids: list[str] = []
    for tool_call in _assistant_tool_calls(message):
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


def _tool_call_function(tool_call: Any) -> Any:
    if isinstance(tool_call, dict):
        return tool_call.get("function") or {}
    return getattr(tool_call, "function", None)


def _function_value(function: Any, key: str) -> Any:
    if isinstance(function, dict):
        return function.get(key)
    return getattr(function, key, None)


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


def _get_encoding(encoding_name: str = DEFAULT_ENCODING) -> Any | None:
    try:
        import tiktoken

        return tiktoken.get_encoding(encoding_name)
    except Exception:
        return None


def _count_text_tokens(text: Any, encoding: Any | None = None) -> int:
    if text is None:
        return 0
    normalized = str(text)
    if not normalized:
        return 0
    if encoding is not None:
        return len(encoding.encode(normalized))
    return max(1, len(normalized) // 4)


def count_message_tokens(message: Any, encoding: Any | None = None) -> int:
    """Estimate tokens for one OpenAI-style message."""
    total = 4  # Approximate chat-message framing overhead.
    role = _message_role(message)
    total += _count_text_tokens(role or "", encoding)
    total += _count_text_tokens(_message_content(message), encoding)

    if isinstance(message, dict):
        total += _count_text_tokens(message.get("name"), encoding)
    else:
        total += _count_text_tokens(getattr(message, "name", None), encoding)

    tool_call_id = _tool_result_id(message)
    total += _count_text_tokens(tool_call_id, encoding)

    for tool_call in _assistant_tool_calls(message):
        if isinstance(tool_call, dict):
            total += _count_text_tokens(tool_call.get("id"), encoding)
            total += _count_text_tokens(tool_call.get("type"), encoding)
        else:
            total += _count_text_tokens(getattr(tool_call, "id", None), encoding)
            total += _count_text_tokens(getattr(tool_call, "type", None), encoding)
        function = _tool_call_function(tool_call)
        total += _count_text_tokens(_function_value(function, "name"), encoding)
        total += _count_text_tokens(_function_value(function, "arguments"), encoding)

    return total


def count_messages_tokens(messages: list[Any], encoding: Any | None = None) -> int:
    return sum(count_message_tokens(message, encoding=encoding) for message in messages)


def should_compress(messages: list[Any], max_tokens: int) -> bool:
    encoding = _get_encoding()
    return count_messages_tokens(messages, encoding=encoding) > max_tokens


class ContextManager:
    def __init__(
        self,
        max_messages: int | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        encoding_name: str = DEFAULT_ENCODING,
    ) -> None:
        if max_messages is not None and max_messages < 2:
            raise ValueError("max_messages 必须至少为 2，以保留 system 和最新 user")
        if max_tokens < 1:
            raise ValueError("max_tokens 必须大于 0")
        self.max_messages = max_messages
        self.max_tokens = max_tokens
        self.encoding_name = encoding_name

    def _encoding(self) -> Any | None:
        return _get_encoding(self.encoding_name)

    def _tokens(self, messages: list[Any], encoding: Any | None) -> int:
        return count_messages_tokens(messages, encoding=encoding)

    def compress(self, messages: list[Any]) -> list[Any]:
        encoding = self._encoding()
        system_message = next(
            (message for message in messages if _message_role(message) == "system"),
            None,
        )
        groups = _message_groups(messages)
        latest_user_group = next(
            (
                group
                for group in reversed(groups)
                if len(group) == 1 and _message_role(group[0]) == "user"
            ),
            None,
        )

        selected_reversed: list[list[Any]] = []
        if latest_user_group is not None:
            selected_reversed.append(latest_user_group)

        def build(candidate_groups_reversed: list[list[Any]]) -> list[Any]:
            selected = [
                message
                for group in reversed(candidate_groups_reversed)
                for message in group
            ]
            if system_message is None:
                return selected
            return [system_message, *selected]

        # Always keep system + latest user even if that exceeds the budget.
        selected_ids = {id(group) for group in selected_reversed}
        for group in reversed(groups):
            if id(group) in selected_ids:
                continue
            candidate_reversed = [*selected_reversed, group]
            candidate = build(candidate_reversed)
            if self._tokens(candidate, encoding) > self.max_tokens:
                continue
            selected_reversed = candidate_reversed
            selected_ids.add(id(group))

        return build(selected_reversed)
