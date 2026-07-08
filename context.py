"""Token-budget context management with deterministic history summaries."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re
from typing import Any

DEFAULT_MAX_TOKENS = 8000
DEFAULT_ENCODING = "cl100k_base"
SUMMARY_ROLE = "system"
SUMMARY_PREFIX = "History summary:"
MAX_SUMMARY_ITEMS = 6
MAX_SUMMARY_TEXT_CHARS = 120
SENSITIVE_KEYS = {
    "api_key",
    "apikey",
    "token",
    "access_token",
    "secret",
    "password",
    "authorization",
    "openai_api_key",
    "cnb_token",
}
SENSITIVE_PATTERN = re.compile(
    r"(?i)([\"']?\b(api_key|apikey|token|access_token|secret|password|authorization|OPENAI_API_KEY|CNB_TOKEN)\b[\"']?\s*[:=]\s*[\"']?)"
    r"([^\"'\n,;}\s]+)"
)
SENSITIVE_NAME_PATTERN = re.compile(
    r"(?i)\b(api_key|apikey|token|access_token|secret|password|authorization|OPENAI_API_KEY|CNB_TOKEN)\b"
)


@dataclass(frozen=True)
class ContextOverview:
    message_count: int
    token_count: int
    max_tokens: int
    over_budget: bool
    has_summary: bool
    has_system: bool
    has_latest_user: bool
    token_estimator: str

    def describe(self) -> str:
        return "\n".join(
            [
                "当前上下文概览：",
                f"- messages 数量: {self.message_count}",
                f"- 估算 token 数: {self.token_count}",
                f"- max token budget: {self.max_tokens}",
                f"- 是否超过预算: {'是' if self.over_budget else '否'}",
                f"- 是否存在 summary message: {'是' if self.has_summary else '否'}",
                f"- system message 是否存在: {'是' if self.has_system else '否'}",
                f"- 最新 user message 是否存在: {'是' if self.has_latest_user else '否'}",
                f"- token 估算方式: {self.token_estimator}",
            ]
        )


@dataclass(frozen=True)
class ContextCompressionStats:
    before_message_count: int
    after_message_count: int
    before_token_count: int
    after_token_count: int
    dropped_message_count: int
    summary_generated: bool
    summary_retained: bool
    tool_call_chain_complete: bool
    dropped_tool_call_groups: int
    token_estimator: str

    def describe(self) -> str:
        return "\n".join(
            [
                "最近一次上下文裁剪详情：",
                f"- 裁剪前消息数: {self.before_message_count}",
                f"- 裁剪后消息数: {self.after_message_count}",
                f"- 裁剪前 token 数: {self.before_token_count}",
                f"- 裁剪后 token 数: {self.after_token_count}",
                f"- 被裁掉消息数: {self.dropped_message_count}",
                f"- 是否生成 summary message: {'是' if self.summary_generated else '否'}",
                f"- summary message 是否被保留: {'是' if self.summary_retained else '否'}",
                f"- tool_call 链是否完整: {'是' if self.tool_call_chain_complete else '否'}",
                f"- 丢弃的 tool_call 组数量: {self.dropped_tool_call_groups}",
                f"- token 估算方式: {self.token_estimator}",
            ]
        )


def _message_role(message: Any) -> str | None:
    if isinstance(message, dict):
        return message.get("role")
    return getattr(message, "role", None) or "assistant"


def _message_content(message: Any) -> Any:
    if isinstance(message, dict):
        return message.get("content")
    return getattr(message, "content", None)


def _message_name(message: Any) -> Any:
    if isinstance(message, dict):
        return message.get("name")
    return getattr(message, "name", None)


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


def _redact_sensitive_text(text: Any) -> str:
    normalized = "" if text is None else str(text)
    normalized = SENSITIVE_PATTERN.sub(lambda match: f"{match.group(1)}<redacted>", normalized)
    return SENSITIVE_NAME_PATTERN.sub("<redacted>", normalized)


def _safe_snippet(text: Any, max_chars: int = MAX_SUMMARY_TEXT_CHARS) -> str:
    redacted = _redact_sensitive_text(text)
    compact = " ".join(redacted.split())
    if len(compact) <= max_chars:
        return compact
    return compact[: max(0, max_chars - 14)] + "...[truncated]"


def _summary_message(content: str) -> dict[str, str]:
    return {"role": SUMMARY_ROLE, "content": f"{SUMMARY_PREFIX}\n{content}"}


def _is_summary_message(message: Any) -> bool:
    return (
        _message_role(message) == SUMMARY_ROLE
        and isinstance(_message_content(message), str)
        and str(_message_content(message)).startswith(SUMMARY_PREFIX)
    )


def _append_unique(values: list[str], value: str) -> None:
    if value and value not in values:
        values.append(value)


def _extract_paths_from_text(text: Any) -> list[str]:
    compact = _redact_sensitive_text(text)
    candidates = re.findall(r"[\w./\\-]+\.[A-Za-z0-9_]+", compact)
    unsafe_parts = {".env", ".git", ".venv", "__pycache__", ".pytest_cache"}
    paths: list[str] = []
    for candidate in candidates:
        normalized = candidate.replace("\\", "/").strip(".,;:()[]{}")
        if any(part in normalized.split("/") for part in unsafe_parts):
            continue
        _append_unique(paths, normalized)
    return paths


def _summarize_history(groups: list[list[Any]]) -> dict[str, str] | None:
    user_goals: list[str] = []
    tools: list[str] = []
    paths: list[str] = []
    approvals: list[str] = []
    tests: list[str] = []
    final_answers: list[str] = []

    for group in groups:
        for message in group:
            role = _message_role(message)
            content = _message_content(message)
            if role == "user":
                _append_unique(user_goals, _safe_snippet(content))
            elif role == "assistant":
                call_ids = _assistant_tool_call_ids(message)
                if call_ids:
                    for tool_call in _assistant_tool_calls(message):
                        function = _tool_call_function(tool_call)
                        tool_name = _safe_snippet(_function_value(function, "name"), 60)
                        arguments = _redact_sensitive_text(_function_value(function, "arguments"))
                        _append_unique(tools, tool_name)
                        for path in _extract_paths_from_text(arguments):
                            _append_unique(paths, path)
                elif content:
                    _append_unique(final_answers, _safe_snippet(content))
            elif role == "tool":
                content_text = _redact_sensitive_text(content)
                for path in _extract_paths_from_text(content_text):
                    _append_unique(paths, path)
                lowered = content_text.casefold()
                if "\u7528\u6237\u5df2\u786e\u8ba4" in content_text or "confirmed" in lowered:
                    _append_unique(approvals, "write tool confirmed by user")
                if (
                    "\u7528\u6237\u62d2\u7edd" in content_text
                    or "\u672a\u83b7\u7528\u6237\u6279\u51c6" in content_text
                ):
                    _append_unique(approvals, "write tool rejected or canceled")
                if "pytest" in lowered or "exit_code:" in lowered:
                    status = "tests passed" if "exit_code: 0" in lowered else "tests failed or need more fixes"
                    _append_unique(tests, status)

    sections: list[str] = []
    if user_goals:
        sections.append("Historical user goals: " + "; ".join(user_goals[-MAX_SUMMARY_ITEMS:]))
    if tools:
        sections.append("Key tools: " + ", ".join(tools[-MAX_SUMMARY_ITEMS:]))
    if paths:
        sections.append("Related files: " + ", ".join(paths[-MAX_SUMMARY_ITEMS:]))
    if approvals:
        sections.append("Write approvals: " + "; ".join(approvals[-MAX_SUMMARY_ITEMS:]))
    if tests:
        sections.append("Test results: " + "; ".join(tests[-MAX_SUMMARY_ITEMS:]))
    if final_answers:
        sections.append("Recent answer: " + "; ".join(final_answers[-2:]))
    if not sections:
        return None
    return _summary_message("\n".join(sections))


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


def _count_invalid_tool_call_groups(messages: list[Any]) -> int:
    invalid = 0
    index = 0
    while index < len(messages):
        message = messages[index]
        role = _message_role(message)
        if role == "tool":
            invalid += 1
            index += 1
            continue

        call_ids = _assistant_tool_call_ids(message) if role == "assistant" else []
        if not call_ids:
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
        if not is_complete:
            invalid += 1
        index = next_index
    return invalid


def _tool_call_chain_is_complete(messages: list[Any]) -> bool:
    return _count_invalid_tool_call_groups(
        [message for message in messages if not _is_summary_message(message)]
    ) == 0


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

    total += _count_text_tokens(_message_name(message), encoding)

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
        self.last_compression: ContextCompressionStats | None = None

    def _encoding(self) -> Any | None:
        return _get_encoding(self.encoding_name)

    def _token_estimator(self, encoding: Any | None) -> str:
        return f"tiktoken:{self.encoding_name}" if encoding is not None else "fallback"

    def _tokens(self, messages: list[Any], encoding: Any | None) -> int:
        return count_messages_tokens(messages, encoding=encoding)

    def inspect(self, messages: list[Any]) -> ContextOverview:
        encoding = self._encoding()
        token_count = self._tokens(messages, encoding)
        return ContextOverview(
            message_count=len(messages),
            token_count=token_count,
            max_tokens=self.max_tokens,
            over_budget=token_count > self.max_tokens,
            has_summary=any(_is_summary_message(message) for message in messages),
            has_system=any(_message_role(message) == "system" for message in messages),
            has_latest_user=any(_message_role(message) == "user" for message in messages),
            token_estimator=self._token_estimator(encoding),
        )

    def reset_observation(self) -> None:
        self.last_compression = None

    def _record_compression(
        self,
        before_messages: list[Any],
        after_messages: list[Any],
        before_token_count: int,
        after_token_count: int,
        summary_generated: bool,
        encoding: Any | None,
    ) -> None:
        before_ids = {id(message) for message in before_messages}
        after_ids = {id(message) for message in after_messages}
        retained_original_count = sum(
            1 for message in after_messages if id(message) in before_ids
        )
        dropped_message_count = max(0, len(before_messages) - retained_original_count)
        if dropped_message_count == 0:
            self.last_compression = None
            return

        source_messages = [
            message for message in before_messages if not _is_summary_message(message)
        ]
        valid_groups = _message_groups(source_messages)
        dropped_tool_call_groups = _count_invalid_tool_call_groups(source_messages)
        for group in valid_groups:
            has_tool_call = any(
                _message_role(message) == "assistant"
                and bool(_assistant_tool_call_ids(message))
                for message in group
            )
            if has_tool_call and not all(id(message) in after_ids for message in group):
                dropped_tool_call_groups += 1

        self.last_compression = ContextCompressionStats(
            before_message_count=len(before_messages),
            after_message_count=len(after_messages),
            before_token_count=before_token_count,
            after_token_count=after_token_count,
            dropped_message_count=dropped_message_count,
            summary_generated=summary_generated,
            summary_retained=any(_is_summary_message(message) for message in after_messages),
            tool_call_chain_complete=_tool_call_chain_is_complete(after_messages),
            dropped_tool_call_groups=dropped_tool_call_groups,
            token_estimator=self._token_estimator(encoding),
        )

    def compress(self, messages: list[Any]) -> list[Any]:
        encoding = self._encoding()
        before_messages = list(messages)
        before_token_count = self._tokens(before_messages, encoding)

        def finalize(
            result: list[Any],
            summary_generated: bool = False,
        ) -> list[Any]:
            self._record_compression(
                before_messages,
                result,
                before_token_count,
                self._tokens(result, encoding),
                summary_generated,
                encoding,
            )
            return result

        system_message = next(
            (message for message in messages if _message_role(message) == "system"),
            None,
        )
        groups = _message_groups(
            [message for message in messages if not _is_summary_message(message)]
        )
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

        def build(
            candidate_groups_reversed: list[list[Any]],
            summary: dict[str, str] | None = None,
        ) -> list[Any]:
            selected = [
                message
                for group in reversed(candidate_groups_reversed)
                for message in group
            ]
            if summary is not None:
                selected = [summary, *selected]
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

        omitted_groups = [
            group for group in groups if id(group) not in selected_ids
        ]
        selected = build(selected_reversed)
        if not omitted_groups:
            return finalize(selected)

        summary = _summarize_history(omitted_groups)
        if summary is None:
            return finalize(selected)

        with_summary = build(selected_reversed, summary=summary)
        if self._tokens(with_summary, encoding) <= self.max_tokens:
            return finalize(with_summary, summary_generated=True)

        # If summary does not fit with the recent window, drop older selected
        # groups before dropping the summary. Never drop latest user.
        compact_reversed = list(selected_reversed)
        while len(compact_reversed) > (1 if latest_user_group is not None else 0):
            compact_reversed.pop()
            candidate = build(compact_reversed, summary=summary)
            if self._tokens(candidate, encoding) <= self.max_tokens:
                return finalize(candidate, summary_generated=True)

        candidate = build(compact_reversed, summary=summary)
        if self._tokens(candidate, encoding) <= self.max_tokens:
            return finalize(candidate, summary_generated=True)
        return finalize(build(compact_reversed), summary_generated=True)
