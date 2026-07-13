"""Thread-safe adapter between FastAPI and the existing AgentSession."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import threading
import uuid
from pathlib import Path
from typing import Any

from agent import APPROVAL_REQUIRED_TOOLS
from context import ContextManager
from main import build_agent
from memory import MemoryStoreError, VectorMemory
from session import AgentSession
from trace import summarize_args, summarize_text

from web.backend.schemas import (
    PendingApproval,
    TaskStateResponse,
    TaskStatus,
    TerminalEntry,
    ToolOutputSummary,
    WorkspaceTask,
)

MAX_TERMINAL_ITEMS = 200
MAX_TERMINAL_TEXT_CHARS = 4000


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _task_title_from_prompt(prompt: str) -> str:
    compact = " ".join(prompt.split())
    if not compact:
        return "New task"
    if len(compact) <= 42:
        return compact
    return compact[:39] + "..."


def _terminal_text(text: str) -> str:
    normalized = str(text)
    if len(normalized) <= MAX_TERMINAL_TEXT_CHARS:
        return normalized
    return normalized[:MAX_TERMINAL_TEXT_CHARS] + "\n...[truncated]"


@dataclass
class TaskSnapshot:
    id: str
    title: str
    status: TaskStatus = "idle"
    created_at: str = field(default_factory=_utc_now)
    updated_at: str = field(default_factory=_utc_now)
    summary: str = ""
    unread: bool = False
    has_changes: bool = False
    selected_skills: list[str] = field(default_factory=list)
    prompt: str = ""
    final_answer: str | None = None
    error: str | None = None
    pending_approval: PendingApproval | None = None
    tool_outputs: list[ToolOutputSummary] = field(default_factory=list)
    trace_text: str = "No task trace yet."
    report_text: str = "No task report yet."
    changes_text: str = "No recent Agent changes."
    context_overview: str = "Agent session has not started yet."
    context_detail: str = "Agent session has not started yet."
    terminal_entries: list[TerminalEntry] = field(default_factory=list)

    def as_workspace_task(self) -> WorkspaceTask:
        return WorkspaceTask(
            id=self.id,
            title=self.title,
            status=self.status,
            created_at=self.created_at,
            updated_at=self.updated_at,
            summary=self.summary,
            unread=self.unread,
            has_pending_approval=self.pending_approval is not None,
            has_changes=self.has_changes,
            selected_skills=list(self.selected_skills),
        )

    def as_state(self) -> TaskStateResponse:
        return TaskStateResponse(
            id=self.id,
            title=self.title,
            status=self.status,
            final_answer=self.final_answer,
            error=self.error,
            pending_approval=self.pending_approval,
            tool_outputs=list(self.tool_outputs),
            updated_at=self.updated_at,
            selected_skills=list(self.selected_skills),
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
        self._memory_path = Path(memory_path or ".memory/memories.json")
        self._memory: VectorMemory | None = (
            session.long_term_memory
            if session is not None and session.long_term_memory is not None
            else None
        )
        self._tasks: dict[str, TaskSnapshot] = {}
        self._active_task_id: str | None = None

        self.session = session
        with self._condition:
            self._create_task_locked(title="New task", make_active=True)

    def _build_default_session(self) -> AgentSession:
        agent = build_agent(approval_callback=self.approval_callback)
        return AgentSession(
            agent,
            context_manager=ContextManager(max_tokens=8000),
            long_term_memory=self._require_memory(),
        )

    def _ensure_session(self) -> AgentSession:
        if self.session is None:
            self.session = self._build_default_session()
        return self.session

    def _active_task_locked(self) -> TaskSnapshot:
        if self._active_task_id is None or self._active_task_id not in self._tasks:
            return self._create_task_locked(title="New task", make_active=True)
        return self._tasks[self._active_task_id]

    def _create_task_locked(self, title: str | None = None, make_active: bool = True) -> TaskSnapshot:
        task = TaskSnapshot(id=f"task_{uuid.uuid4().hex[:10]}", title=(title or "New task").strip() or "New task")
        self._tasks[task.id] = task
        if make_active:
            self._active_task_id = task.id
        return task

    def list_tasks(self) -> list[WorkspaceTask]:
        with self._condition:
            tasks = [task.as_workspace_task() for task in self._tasks.values()]
        return sorted(tasks, key=lambda item: item.updated_at, reverse=True)

    def active_task_id(self) -> str | None:
        with self._condition:
            return self._active_task_id

    def create_task(self, title: str | None = None) -> WorkspaceTask:
        with self._condition:
            return self._create_task_locked(title=title or "New task", make_active=True).as_workspace_task()

    def get_task(self, task_id: str) -> TaskSnapshot | None:
        with self._condition:
            return self._tasks.get(task_id)

    def update_task(
        self,
        task_id: str,
        title: str | None = None,
        selected_skills: list[str] | None = None,
    ) -> WorkspaceTask | None:
        with self._condition:
            task = self._tasks.get(task_id)
            if task is None:
                return None
            if title is not None:
                task.title = title.strip() or task.title
            if selected_skills is not None:
                task.selected_skills = list(dict.fromkeys(selected_skills))
            task.updated_at = _utc_now()
            return task.as_workspace_task()

    def delete_task(self, task_id: str) -> tuple[bool, str]:
        with self._condition:
            task = self._tasks.get(task_id)
            if task is None:
                return False, "task not found"
            if task.status in {"running", "waiting_approval"}:
                return False, "running or waiting approval tasks cannot be deleted"
            del self._tasks[task_id]
            if self._active_task_id == task_id:
                remaining = sorted(self._tasks.values(), key=lambda item: item.updated_at, reverse=True)
                self._active_task_id = remaining[0].id if remaining else None
            return True, "task deleted"

    def start_task(self, prompt: str) -> bool:
        with self._condition:
            task = self._active_task_locked()
            return self._start_task_locked(task, prompt)

    def start_task_for(self, task_id: str, prompt: str) -> bool:
        with self._condition:
            task = self._tasks.get(task_id)
            if task is None:
                return False
            self._active_task_id = task_id
            return self._start_task_locked(task, prompt)

    def _start_task_locked(self, task: TaskSnapshot, prompt: str) -> bool:
        if self._status in {"running", "waiting_approval"}:
            return False
        clean_prompt = prompt.strip()
        if not clean_prompt:
            return False
        self._status = "running"
        self._final_answer = None
        self._error = None
        self._pending_approval = None
        self._approval_response = None

        task.status = "running"
        task.prompt = clean_prompt
        task.final_answer = None
        task.error = None
        task.pending_approval = None
        task.tool_outputs = []
        task.terminal_entries = []
        task.summary = summarize_text(clean_prompt, max_chars=160)
        if task.title in {"New task", "新任务"}:
            task.title = _task_title_from_prompt(clean_prompt)
        task.updated_at = _utc_now()
        task.unread = False
        self._active_task_id = task.id

        self._worker = threading.Thread(
            target=self._run_task,
            args=(task.id, clean_prompt),
            daemon=True,
        )
        self._worker.start()
        return True

    def _run_task(self, task_id: str, prompt: str) -> None:
        try:
            answer = self._ensure_session().ask(prompt)
        except Exception as exc:  # Keep the API process alive and expose the failure.
            with self._condition:
                error = f"{type(exc).__name__}: {exc}"
                self._status = "failed"
                self._error = error
                self._final_answer = None
                self._pending_approval = None
                task = self._tasks.get(task_id)
                if task is not None:
                    task.status = "failed"
                    task.error = error
                    task.pending_approval = None
                    task.updated_at = _utc_now()
                    task.terminal_entries.append(
                        TerminalEntry(
                            id=f"term_{uuid.uuid4().hex[:10]}",
                            kind="error",
                            stream="stderr",
                            text=_terminal_text(error),
                            status="failed",
                        )
                    )
                    self._snapshot_task_locked(task)
                self._condition.notify_all()
            return

        with self._condition:
            self._status = "completed"
            self._final_answer = answer
            self._pending_approval = None
            task = self._tasks.get(task_id)
            if task is not None:
                task.status = "completed"
                task.final_answer = answer
                task.error = None
                task.pending_approval = None
                task.summary = summarize_text(answer or task.prompt, max_chars=160)
                task.updated_at = _utc_now()
                task.unread = True
                self._snapshot_task_locked(task)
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
            task = self._active_task_locked()
            self._pending_approval = pending
            self._approval_response = None
            self._status = "waiting_approval"
            task.status = "waiting_approval"
            task.pending_approval = pending
            task.updated_at = _utc_now()
            task.terminal_entries.append(
                TerminalEntry(
                    id=f"term_{uuid.uuid4().hex[:10]}",
                    kind="approval",
                    stream="system",
                    text=f"Approval required for {tool_name}: {pending.args_summary}",
                    tool_name=tool_name,
                    status="waiting_approval",
                )
            )
            self._condition.notify_all()
            while self._approval_response is None:
                self._condition.wait()
            approved = bool(self._approval_response)
            task.terminal_entries.append(
                TerminalEntry(
                    id=f"term_{uuid.uuid4().hex[:10]}",
                    kind="approval",
                    stream="system",
                    text=f"Approval {'allowed' if approved else 'rejected'} for {tool_name}",
                    tool_name=tool_name,
                    status="approved" if approved else "rejected",
                )
            )
            self._pending_approval = None
            self._approval_response = None
            task.pending_approval = None
            self._status = "running"
            task.status = "running"
            task.updated_at = _utc_now()
            self._condition.notify_all()
            return approved

    def submit_approval(self, approved: bool) -> bool:
        with self._condition:
            if self._status != "waiting_approval" or self._pending_approval is None:
                return False
            self._approval_response = approved
            self._condition.notify_all()
            return True

    def submit_task_approval(self, task_id: str, approved: bool) -> bool:
        with self._condition:
            if self._active_task_id != task_id:
                return False
        return self.submit_approval(approved)

    def get_task_state(self) -> TaskStateResponse:
        with self._condition:
            task = self._active_task_locked()
            return self._state_for_task_locked(task)

    def get_task_state_for(self, task_id: str) -> TaskStateResponse | None:
        with self._condition:
            task = self._tasks.get(task_id)
            if task is None:
                return None
            return self._state_for_task_locked(task)

    def _state_for_task_locked(self, task: TaskSnapshot) -> TaskStateResponse:
        state = task.as_state()
        if task.id == self._active_task_id:
            state.status = self._status if self._status in {"running", "waiting_approval"} else task.status
            state.final_answer = self._final_answer if self._final_answer is not None else task.final_answer
            state.error = self._error if self._error is not None else task.error
            state.pending_approval = self._pending_approval or task.pending_approval
            state.tool_outputs = self._tool_output_summaries() or task.tool_outputs
        return state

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

    def _snapshot_task_locked(self, task: TaskSnapshot) -> None:
        if self.session is None:
            return
        task.trace_text = self.session.describe_trace()
        task.report_text = self.session.generate_report()
        task.changes_text = self.session.describe_changes()
        task.context_overview = self.session.describe_context()
        task.context_detail = self.session.describe_context_detail()
        task.tool_outputs = self._tool_output_summaries()
        tracker = getattr(self.session, "change_tracker", None)
        task.has_changes = bool(getattr(tracker, "last_changes", ()))
        task.terminal_entries = self._terminal_entries_from_trace(task)

    def _terminal_entries_from_trace(self, task: TaskSnapshot) -> list[TerminalEntry]:
        entries = [
            entry
            for entry in task.terminal_entries
            if entry.kind in {"approval", "error"}
        ]
        if self.session is None or self.session.last_trace is None:
            return entries[-MAX_TERMINAL_ITEMS:]
        for index, event in enumerate(self.session.last_trace.events, start=1):
            if event.kind != "tool_result":
                continue
            text = event.result_summary
            if not text:
                continue
            stream = "stderr" if event.status in {"failed", "pytest_failed", "canceled"} else "stdout"
            entries.append(
                TerminalEntry(
                    id=f"term_{task.id}_{index}",
                    kind="tool_result",
                    stream=stream,
                    text=_terminal_text(text),
                    tool_name=event.tool_name,
                    status=event.status,
                )
            )
        return entries[-MAX_TERMINAL_ITEMS:]

    def _task_or_active_text(self, task_id: str | None, field_name: str, fallback: str) -> str:
        with self._condition:
            task = self._tasks.get(task_id or self._active_task_id or "")
            if task is not None:
                return str(getattr(task, field_name))
        if self.session is None:
            return fallback
        return fallback

    def describe_trace(self, task_id: str | None = None) -> str:
        with self._condition:
            task = self._tasks.get(task_id or self._active_task_id or "")
            if task is not None and (task_id is not None or task.status not in {"running", "waiting_approval"}):
                return task.trace_text
        if self.session is None:
            return "No task trace yet."
        return self.session.describe_trace()

    def generate_report(self, task_id: str | None = None) -> str:
        with self._condition:
            task = self._tasks.get(task_id or self._active_task_id or "")
            if task is not None and (task_id is not None or task.status not in {"running", "waiting_approval"}):
                return task.report_text
        if self.session is None:
            return "No task report yet."
        return self.session.generate_report()

    def describe_context(self, task_id: str | None = None) -> str:
        with self._condition:
            task = self._tasks.get(task_id or self._active_task_id or "")
            if task is not None and (task_id is not None or task.status not in {"running", "waiting_approval"}):
                return task.context_overview
        if self.session is None:
            return "Agent session has not started yet."
        return self.session.describe_context()

    def describe_context_detail(self, task_id: str | None = None) -> str:
        with self._condition:
            task = self._tasks.get(task_id or self._active_task_id or "")
            if task is not None and (task_id is not None or task.status not in {"running", "waiting_approval"}):
                return task.context_detail
        if self.session is None:
            return "Agent session has not started yet."
        return self.session.describe_context_detail()

    def describe_changes(self, task_id: str | None = None) -> str:
        with self._condition:
            task = self._tasks.get(task_id or self._active_task_id or "")
            if task is not None and (task_id is not None or task.status not in {"running", "waiting_approval"}):
                return task.changes_text
        if self.session is None:
            return "No recent Agent changes."
        return self.session.describe_changes()

    def terminal_entries(self, task_id: str | None = None) -> list[TerminalEntry]:
        with self._condition:
            task = self._tasks.get(task_id or self._active_task_id or "")
            if task is None:
                return []
            return list(task.terminal_entries[-MAX_TERMINAL_ITEMS:])

    def rollback(self) -> str:
        if self.session is None:
            return "No Agent session is available for rollback."
        text = self.session.rollback()
        with self._condition:
            task = self._active_task_locked()
            task.changes_text = self.session.describe_changes()
            tracker = getattr(self.session, "change_tracker", None)
            task.has_changes = bool(getattr(tracker, "last_changes", ()))
            task.terminal_entries.append(
                TerminalEntry(
                    id=f"term_{uuid.uuid4().hex[:10]}",
                    kind="rollback",
                    stream="system",
                    text=_terminal_text(text),
                    status="ok",
                )
            )
        return text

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

    def clear_memories(self) -> int:
        memory = self._require_memory()
        return memory.clear_memories()

    def _require_memory(self) -> VectorMemory:
        if self._memory is None:
            self._memory = VectorMemory(path=self._memory_path)
        if self._memory is None:
            raise MemoryStoreError("long-term memory is not enabled")
        return self._memory
