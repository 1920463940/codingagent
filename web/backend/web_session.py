"""Thread-safe adapter between FastAPI and the existing AgentSession."""

from __future__ import annotations

import threading
import uuid
from pathlib import Path
from typing import Any

from agent import APPROVAL_REQUIRED_TOOLS
from context import ContextManager
from main import build_agent
from memory import MemoryStoreError, VectorMemory
from session import AgentSession
from trace import summarize_args

from web.backend.schemas import (
    PendingApproval,
    TaskStateResponse,
    TaskStatus,
    ToolOutputSummary,
)


class WebSessionAdapter:
    """Run one AgentSession task at a time and bridge write approvals to HTTP."""

    def __init__(self, session: AgentSession | None = None, memory_path: str | Path | None = None) -> None:
        self._condition = threading.Condition()
        self._status: TaskStatus = "idle"
        self._final_answer: str | None = None
        self._error: str | None = None
        self._pending_approval: PendingApproval | None = None
        self._approval_response: bool | None = None
        self._worker: threading.Thread | None = None
        self._memory = (
            session.long_term_memory
            if session is not None and session.long_term_memory is not None
            else VectorMemory(path=memory_path or ".memory/memories.json")
        )

        self.session = session

    def _build_default_session(self) -> AgentSession:
        agent = build_agent(approval_callback=self.approval_callback)
        return AgentSession(
            agent,
            context_manager=ContextManager(max_tokens=8000),
            long_term_memory=self._memory,
        )

    def _ensure_session(self) -> AgentSession:
        if self.session is None:
            self.session = self._build_default_session()
        return self.session

    def start_task(self, prompt: str) -> bool:
        with self._condition:
            if self._status in {"running", "waiting_approval"}:
                return False
            self._status = "running"
            self._final_answer = None
            self._error = None
            self._pending_approval = None
            self._approval_response = None
            self._worker = threading.Thread(
                target=self._run_task,
                args=(prompt,),
                daemon=True,
            )
            self._worker.start()
            return True

    def _run_task(self, prompt: str) -> None:
        try:
            answer = self._ensure_session().ask(prompt)
        except Exception as exc:  # Keep the API process alive and expose the failure.
            with self._condition:
                self._status = "failed"
                self._error = f"{type(exc).__name__}: {exc}"
                self._pending_approval = None
                self._condition.notify_all()
            return

        with self._condition:
            self._status = "completed"
            self._final_answer = answer
            self._pending_approval = None
            self._condition.notify_all()

    def approval_callback(self, tool_name: str, args: dict[str, Any]) -> bool:
        if tool_name not in APPROVAL_REQUIRED_TOOLS:
            return True

        pending = PendingApproval(
            id=f"approval_{uuid.uuid4().hex[:12]}",
            tool_name=tool_name,
            args_summary=summarize_args(args, max_chars=800),
        )
        with self._condition:
            self._pending_approval = pending
            self._approval_response = None
            self._status = "waiting_approval"
            self._condition.notify_all()
            while self._approval_response is None:
                self._condition.wait()
            approved = bool(self._approval_response)
            self._pending_approval = None
            self._approval_response = None
            self._status = "running"
            self._condition.notify_all()
            return approved

    def submit_approval(self, approved: bool) -> bool:
        with self._condition:
            if self._status != "waiting_approval" or self._pending_approval is None:
                return False
            self._approval_response = approved
            self._condition.notify_all()
            return True

    def get_task_state(self) -> TaskStateResponse:
        with self._condition:
            return TaskStateResponse(
                status=self._status,
                final_answer=self._final_answer,
                error=self._error,
                pending_approval=self._pending_approval,
                tool_outputs=self._tool_output_summaries(),
            )

    def _tool_output_summaries(self) -> list[ToolOutputSummary]:
        if self.session is None:
            return []
        trace = self.session.last_trace
        if trace is None:
            return []
        return [
            ToolOutputSummary(
                tool_name=event.tool_name or "",
                status=event.status,
                result_summary=event.result_summary,
            )
            for event in trace.events
            if event.kind == "tool_result"
        ]

    def describe_trace(self) -> str:
        if self.session is None:
            return "No task trace yet."
        return self.session.describe_trace()

    def generate_report(self) -> str:
        if self.session is None:
            return "No task report yet."
        return self.session.generate_report()

    def describe_context(self) -> str:
        if self.session is None:
            return "Agent session has not started yet."
        return self.session.describe_context()

    def describe_context_detail(self) -> str:
        if self.session is None:
            return "Agent session has not started yet."
        return self.session.describe_context_detail()

    def describe_changes(self) -> str:
        if self.session is None:
            return "No recent Agent changes."
        return self.session.describe_changes()

    def list_memories(self) -> list[dict[str, Any]]:
        memory = self._require_memory()
        return memory.list_memories()

    def add_memory(self, text: str, tags: list[str] | None = None) -> dict[str, Any]:
        memory = self._require_memory()
        return memory.add_memory(text, tags=tags or [])

    def search_memory(self, keyword: str) -> list[dict[str, Any]]:
        memory = self._require_memory()
        return memory.search_memory(keyword)

    def semantic_search_memory(self, query: str) -> list[dict[str, Any]]:
        memory = self._require_memory()
        semantic_search = getattr(memory, "semantic_search", None)
        if semantic_search is None:
            return []
        return semantic_search(query, top_k=5)

    def delete_memory(self, memory_id: str) -> bool:
        memory = self._require_memory()
        return memory.delete_memory(memory_id)

    def _require_memory(self) -> VectorMemory:
        if self._memory is None:
            raise MemoryStoreError("long-term memory is not enabled")
        return self._memory
