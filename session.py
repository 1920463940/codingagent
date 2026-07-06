"""In-process multi-turn conversation state for the coding agent."""

from __future__ import annotations

from typing import Any

from agent import Agent


class AgentSession:
    """Keep one system prompt and the complete history for a CLI session."""

    def __init__(self, agent: Agent) -> None:
        self.agent = agent
        self.system_prompt = agent.system_prompt
        self.messages: list[Any] = []
        self.clear()

    def ask(self, user_input: str) -> str:
        self.messages.append({"role": "user", "content": user_input})
        return self.agent.run_messages(self.messages)

    def clear(self) -> None:
        self.messages[:] = [{"role": "system", "content": self.system_prompt}]

