"""In-process multi-turn conversation state for the coding agent."""

from __future__ import annotations

from typing import Any

from agent import Agent
from changes import ChangeTracker
from context import ContextManager
from memory import LongTermMemory, MemoryStoreError
from trace import TaskTrace


STATE_SCHEMA_VERSION = 1
SUMMARY_PREFIX = "History summary:"


def _value(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, list | tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    model_dump = getattr(value, "model_dump", None)
    if callable(model_dump):
        return _jsonable(model_dump())
    return str(value)


def _normalize_tool_call(tool_call: Any) -> dict[str, Any]:
    function = _value(tool_call, "function", {}) or {}
    name = _value(function, "name", "") or ""
    arguments = _value(function, "arguments", "") or ""
    return {
        "id": str(_value(tool_call, "id", "") or ""),
        "type": str(_value(tool_call, "type", "function") or "function"),
        "function": {
            "name": str(name),
            "arguments": str(arguments),
        },
    }


def _normalize_message(message: Any) -> dict[str, Any]:
    role = _value(message, "role", None) or "assistant"
    normalized: dict[str, Any] = {"role": str(role)}
    content = _value(message, "content", None)
    if content is not None or normalized["role"] in {"assistant", "tool"}:
        normalized["content"] = _jsonable(content)

    name = _value(message, "name", None)
    if name:
        normalized["name"] = str(name)

    if normalized["role"] == "assistant":
        tool_calls = _value(message, "tool_calls", None) or []
        if tool_calls:
            normalized["tool_calls"] = [
                _normalize_tool_call(tool_call) for tool_call in tool_calls
            ]

    if normalized["role"] == "tool":
        normalized["tool_call_id"] = str(_value(message, "tool_call_id", "") or "")

    return normalized


def _is_history_summary(message: dict[str, Any]) -> bool:
    return (
        message.get("role") == "system"
        and isinstance(message.get("content"), str)
        and str(message.get("content")).startswith(SUMMARY_PREFIX)
    )


class AgentSession:
    """Keep one system prompt and the complete history for a CLI session."""

    def __init__(
        self,
        agent: Agent,
        context_manager: ContextManager | None = None,
        long_term_memory: LongTermMemory | None = None,
    ) -> None:
        self.agent = agent
        self.context_manager = context_manager
        self.long_term_memory = long_term_memory
        self.change_tracker = ChangeTracker()
        self.last_trace: TaskTrace | None = None
        self.system_prompt = agent.system_prompt
        self.messages: list[Any] = []
        self.clear()

    def ask(self, user_input: str) -> str:
        trace = TaskTrace(user_input=user_input)
        self.last_trace = trace
        self.messages.append({"role": "user", "content": user_input})
        if self.context_manager is not None:
            self.messages[:] = self.context_manager.compress(self.messages)
        self.change_tracker.begin_task()
        try:
            return self.agent.run_messages(
                self.messages,
                change_tracker=self.change_tracker,
                trace=trace,
            )
        finally:
            self.change_tracker.finish_task()
            trace.set_changed_files(
                [change.path for change in self.change_tracker.last_task_changes]
            )

    def describe_changes(self) -> str:
        return self.change_tracker.describe()

    def rollback(self) -> str:
        return self.change_tracker.rollback()

    def describe_trace(self) -> str:
        if self.last_trace is None:
            return "当前会话还没有可显示的运行轨迹。"
        return self.last_trace.describe()

    def generate_report(self) -> str:
        if self.last_trace is None:
            return "当前会话还没有可生成报告的任务轨迹。"
        return self.last_trace.to_markdown()

    def describe_context(self) -> str:
        if self.context_manager is None:
            return "当前会话未启用 ContextManager。"
        return self.context_manager.inspect(self.messages).describe()

    def describe_context_detail(self) -> str:
        if self.context_manager is None:
            return "当前会话未启用 ContextManager。"
        if self.context_manager.last_compression is None:
            return "当前会话尚未发生上下文裁剪。"
        return self.context_manager.last_compression.describe()

    def remember(self, text: str) -> str:
        if self.long_term_memory is None:
            return "当前会话未启用长期记忆。"
        if not text:
            return "请在 /remember 后输入要保存的内容。"
        try:
            record = self.long_term_memory.add_memory(text, tags=[])
        except MemoryStoreError as exc:
            return f"长期记忆写入失败: {exc}"
        return f"已保存长期记忆: {record['id']}"

    def describe_memories(self) -> str:
        if self.long_term_memory is None:
            return "当前会话未启用长期记忆。"
        try:
            records = self.long_term_memory.list_memories()
        except MemoryStoreError as exc:
            return f"长期记忆读取失败: {exc}"
        return self._format_memory_records(records, empty_message="暂无长期记忆。")

    def search_memories(self, keyword: str) -> str:
        if self.long_term_memory is None:
            return "当前会话未启用长期记忆。"
        if not keyword:
            return "请在 /search-memory 后输入关键词。"
        try:
            records = self.long_term_memory.search_memory(keyword)
        except MemoryStoreError as exc:
            return f"长期记忆搜索失败: {exc}"
        return self._format_memory_records(records, empty_message="未找到匹配的长期记忆。")

    def semantic_search_memories(self, query: str) -> str:
        if self.long_term_memory is None:
            return "当前会话未启用长期记忆。"
        if not query:
            return "请在 /semantic-memory 后输入问题。"
        semantic_search = getattr(self.long_term_memory, "semantic_search", None)
        if semantic_search is None:
            return "当前长期记忆不支持语义搜索。"
        try:
            records = semantic_search(query, top_k=5)
        except MemoryStoreError as exc:
            return f"长期记忆语义搜索失败: {exc}"
        return self._format_memory_records(
            records,
            empty_message="未找到匹配的语义记忆。",
            include_similarity=True,
        )

    def forget_memory(self, memory_id: str) -> str:
        if self.long_term_memory is None:
            return "当前会话未启用长期记忆。"
        if not memory_id:
            return "请在 /forget 后输入记忆 id。"
        try:
            deleted = self.long_term_memory.delete_memory(memory_id)
        except MemoryStoreError as exc:
            return f"长期记忆删除失败: {exc}"
        if not deleted:
            return f"未找到长期记忆: {memory_id}"
        return f"已删除长期记忆: {memory_id}"

    def forget_all_memories(self) -> str:
        if self.long_term_memory is None:
            return "当前会话未启用长期记忆。"
        try:
            count = self.long_term_memory.clear_memories()
        except MemoryStoreError as exc:
            return f"长期记忆清空失败: {exc}"
        return f"已清空 {count} 条长期记忆。"

    def _format_memory_records(
        self,
        records: list[dict[str, Any]],
        empty_message: str,
        include_similarity: bool = False,
    ) -> str:
        if not records:
            return empty_message
        lines = ["长期记忆："]
        for index, record in enumerate(records, start=1):
            tags = record.get("tags") or []
            tag_text = f" tags={tags}" if tags else ""
            similarity_text = ""
            if include_similarity:
                similarity_text = f" similarity={float(record.get('similarity', 0.0)):.3f}"
            lines.append(
                f"{index}. {record.get('id', '<unknown>')}: "
                f"{record.get('text', '')}{tag_text}{similarity_text}"
            )
        return "\n".join(lines)

    def clear(self) -> None:
        self.messages[:] = [{"role": "system", "content": self.system_prompt}]
        self.last_trace = None
        if hasattr(self, "change_tracker"):
            self.change_tracker.clear()
        if self.context_manager is not None:
            self.context_manager.reset_observation()

    def export_state(self) -> dict[str, Any]:
        """Return a JSON-serializable conversation state.

        Runtime-only dependencies such as the LLM client, tool registry,
        approval callback, threads, locks, and events intentionally stay out of
        this payload. A caller should create a fresh AgentSession and then call
        restore_state().
        """
        return {
            "schema_version": STATE_SCHEMA_VERSION,
            "system_prompt": self.system_prompt,
            "messages": [_normalize_message(message) for message in self.messages],
        }

    def restore_state(self, state: dict[str, Any]) -> None:
        """Restore a previously exported message chain into this session."""
        messages_value = state.get("messages") if isinstance(state, dict) else None
        raw_messages = messages_value if isinstance(messages_value, list) else []
        normalized_messages = [_normalize_message(message) for message in raw_messages]

        system_prompt = (
            state.get("system_prompt")
            if isinstance(state, dict) and isinstance(state.get("system_prompt"), str)
            else self.system_prompt
        )
        prompt_message: dict[str, Any] | None = None
        restored: list[dict[str, Any]] = []

        for message in normalized_messages:
            if message.get("role") != "system" or _is_history_summary(message):
                restored.append(message)
                continue
            if prompt_message is None:
                prompt_message = message
                if isinstance(message.get("content"), str):
                    system_prompt = str(message["content"])
            elif message.get("content") != prompt_message.get("content"):
                restored.append(message)

        self.system_prompt = system_prompt
        first_system = prompt_message or {"role": "system", "content": self.system_prompt}
        self.messages[:] = [first_system, *restored]
        self.last_trace = None
        if hasattr(self, "change_tracker"):
            self.change_tracker.clear()
        if self.context_manager is not None:
            self.context_manager.reset_observation()
