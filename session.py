"""In-process multi-turn conversation state for the coding agent."""

from __future__ import annotations

from typing import Any

from agent import Agent
from changes import ChangeTracker
from context import ContextManager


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
        self.system_prompt = agent.system_prompt
        self.messages: list[Any] = []
        self.clear()

    def ask(self, user_input: str) -> str:
        self.messages.append({"role": "user", "content": user_input})
        if self.context_manager is not None:
            self.messages[:] = self.context_manager.compress(self.messages)
        self.change_tracker.begin_task()
        try:
            return self.agent.run_messages(
                self.messages,
                change_tracker=self.change_tracker,
            )
        finally:
            self.change_tracker.finish_task()

    def describe_changes(self) -> str:
        return self.change_tracker.describe()

    def rollback(self) -> str:
        return self.change_tracker.rollback()

    def clear(self) -> None:
        self.messages[:] = [{"role": "system", "content": self.system_prompt}]
        if hasattr(self, "change_tracker"):
            self.change_tracker.clear()

