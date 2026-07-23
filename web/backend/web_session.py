"""Compatibility adapter between FastAPI routes and ConversationManager."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from coding_agent.config import AppConfig
from coding_agent.repositories import ConversationRepository, RuntimeStateStore
from web.backend.conversation_manager import ConversationManager, SessionFactory
from web.backend.schemas import TaskStateResponse, TerminalEntry, WorkspaceTask


class WebSessionAdapter:
    """Keep the legacy API surface while using persistent conversations."""

    def __init__(
        self,
        session: Any | None = None,
        memory_path: str | Path | None = None,
        data_root: str | Path | None = None,
        config: AppConfig | None = None,
        repository: ConversationRepository | None = None,
        runtime_store: RuntimeStateStore | None = None,
        session_factory: SessionFactory | None = None,
    ) -> None:
        effective_data_root = data_root
        if effective_data_root is None and memory_path is not None:
            effective_data_root = Path(memory_path).parent / ".web-data"
        if effective_data_root is None and session is not None:
            memory = getattr(session, "long_term_memory", None)
            memory_store_path = getattr(memory, "path", None)
            if memory_store_path is not None:
                effective_data_root = Path(memory_store_path).parent / ".web-data"
        self.manager = ConversationManager(
            data_root=effective_data_root,
            memory_path=memory_path,
            config=config,
            repository=repository,
            runtime_store=runtime_store,
            session_factory=session_factory,
            initial_session=session,
        )

    @property
    def session(self) -> Any | None:
        active_id = self.manager.active_task_id()
        if active_id is None:
            return None
        return self.manager._sessions.get(active_id)

    def list_tasks(self) -> list[WorkspaceTask]:
        return self.manager.list_tasks()

    def active_task_id(self) -> str | None:
        return self.manager.active_task_id()

    def create_task(self, title: str | None = None) -> WorkspaceTask:
        return self.manager.create_task(title=title)

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        return self.manager.get_task(task_id)

    def update_task(
        self,
        task_id: str,
        title: str | None = None,
        selected_skills: list[str] | None = None,
    ) -> WorkspaceTask | None:
        return self.manager.update_task(
            task_id,
            title=title,
            selected_skills=selected_skills,
        )

    def delete_task(self, task_id: str) -> tuple[bool, str]:
        return self.manager.delete_task(task_id)

    def start_task(self, prompt: str) -> bool:
        started, _message = self.manager.start_task(prompt)
        return started

    def start_task_for(self, task_id: str, prompt: str) -> bool:
        started, _message = self.manager.start_task_for(task_id, prompt)
        return started

    def approval_callback(self, tool_name: str, args: dict[str, Any]) -> bool:
        return self.manager.approval_callback(tool_name, args)

    def submit_approval(self, approved: bool) -> bool:
        return self.manager.submit_approval(approved)

    def submit_task_approval(self, task_id: str, approved: bool) -> bool:
        return self.manager.submit_task_approval(task_id, approved)

    def get_task_state(self) -> TaskStateResponse:
        return self.manager.get_task_state()

    def get_task_state_for(self, task_id: str) -> TaskStateResponse | None:
        return self.manager.get_task_state_for(task_id)

    def describe_trace(self, task_id: str | None = None) -> str:
        return self.manager.describe_trace(task_id)

    def generate_report(self, task_id: str | None = None) -> str:
        return self.manager.generate_report(task_id)

    def describe_context(self, task_id: str | None = None) -> str:
        return self.manager.describe_context(task_id)

    def describe_context_detail(self, task_id: str | None = None) -> str:
        return self.manager.describe_context_detail(task_id)

    def describe_changes(self, task_id: str | None = None) -> str:
        return self.manager.describe_changes(task_id)

    def terminal_entries(self, task_id: str | None = None) -> list[TerminalEntry]:
        return self.manager.terminal_entries(task_id)

    def rollback(self) -> str:
        return self.manager.rollback()

    def list_memories(self) -> list[dict[str, Any]]:
        return self.manager.list_memories()

    def add_memory(self, text: str, tags: list[str] | None = None) -> dict[str, Any]:
        return self.manager.add_memory(text, tags)

    def search_memory(self, keyword: str) -> list[dict[str, Any]]:
        return self.manager.search_memory(keyword)

    def semantic_search_memory(self, query: str) -> list[dict[str, Any]]:
        return self.manager.semantic_search_memory(query)

    def delete_memory(self, memory_id: str) -> bool:
        return self.manager.delete_memory(memory_id)

    def clear_memories(self) -> int:
        return self.manager.clear_memories()
