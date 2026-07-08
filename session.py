"""In-process multi-turn conversation state for the coding agent."""

from __future__ import annotations

from typing import Any

from agent import Agent
from changes import ChangeTracker
from context import ContextManager
from trace import TaskTrace


class AgentSession:
    """Keep one system prompt and the complete history for a CLI session."""

    def __init__(
        self,
        agent: Agent,
        context_manager: ContextManager | None = None,
    ) -> None:
        self.agent = agent
        self.context_manager = context_manager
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

    def clear(self) -> None:
        self.messages[:] = [{"role": "system", "content": self.system_prompt}]
        self.last_trace = None
        if hasattr(self, "change_tracker"):
            self.change_tracker.clear()
        if self.context_manager is not None:
            self.context_manager.reset_observation()

