"""Conversation orchestration for the Web UI."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
import threading
import uuid
from typing import Any, Literal

from agent import APPROVAL_REQUIRED_TOOLS
from coding_agent.config import AppConfig, load_config
from coding_agent.repositories import (
    ConversationRecord,
    ConversationRepository,
    ConversationSummary,
    JsonConversationRepository,
    MySQLConversationRepository,
    RuntimeStateStore,
)
from coding_agent.repositories.conversation_repository import (
    record_to_legacy_dict,
    summary_to_legacy_dict,
)
from coding_agent.repositories.runtime_state_store import RUNTIME_KEYS
from context import ContextManager
from main import build_agent
from memory import MemoryStoreError, VectorMemory
from prompts import SYSTEM_PROMPT
from session import AgentSession
from trace import summarize_args, summarize_text

from web.backend.conversation_store import (
    CONVERSATION_SCHEMA_VERSION,
    ConversationStore,
    ConversationStoreError,
)
from web.backend.schemas import (
    DisplayMessage,
    PendingApproval,
    TaskStateResponse,
    TaskStatus,
    TerminalEntry,
    ToolOutputSummary,
    WorkspaceTask,
)

MAX_TERMINAL_ITEMS = 200
MAX_TERMINAL_TEXT_CHARS = 4000

SessionFactory = Callable[[], Any]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _blank_session_state(system_prompt: str = SYSTEM_PROMPT) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "system_prompt": system_prompt,
        "messages": [{"role": "system", "content": system_prompt}],
    }


def _task_title_from_prompt(prompt: str) -> str:
    compact = " ".join(prompt.split())
    if not compact:
        return "New conversation"
    if len(compact) <= 42:
        return compact
    return compact[:39] + "..."


def _terminal_text(text: Any) -> str:
    normalized = str(text)
    if len(normalized) <= MAX_TERMINAL_TEXT_CHARS:
        return normalized
    return normalized[:MAX_TERMINAL_TEXT_CHARS] + "\n...[truncated]"


def _export_session_state(session: Any, fallback: dict[str, Any] | None = None) -> dict[str, Any]:
    export_state = getattr(session, "export_state", None)
    if callable(export_state):
        state = export_state()
        if isinstance(state, dict):
            return state
    return fallback or _blank_session_state()


def _restore_session_state(session: Any, state: dict[str, Any] | None) -> None:
    if not state:
        return
    restore_state = getattr(session, "restore_state", None)
    if callable(restore_state):
        restore_state(state)


class ConversationManager:
    """Own independent AgentSession instances while enforcing one global run."""

    def __init__(
        self,
        *,
        store: ConversationStore | None = None,
        data_root: str | Path | None = None,
        memory_path: str | Path | None = None,
        config: AppConfig | None = None,
        repository: ConversationRepository | None = None,
        runtime_store: RuntimeStateStore | None = None,
        session_factory: SessionFactory | None = None,
        initial_session: Any | None = None,
    ) -> None:
        if config is not None:
            effective_config = config
        elif data_root is not None:
            effective_config = load_config(data_dir=data_root)
        else:
            effective_config = load_config()
        self.config = effective_config
        effective_data_root = Path(data_root or effective_config.data_dir)
        self.store = store or ConversationStore(effective_data_root)
        if repository is not None:
            self.repository = repository
        elif store is not None or effective_config.conversation_store_backend == "json":
            self.repository = JsonConversationRepository(self.store)
        else:
            self.repository = MySQLConversationRepository(effective_config)
        self._runtime_store = (
            runtime_store
            if runtime_store is not None
            else RuntimeStateStore(effective_data_root)
            if self.repository.backend_name == "mysql"
            else None
        )
        self._condition = threading.Condition()
        self._memory_path = Path(memory_path or ".memory/memories.json")
        self._memory: VectorMemory | None = (
            initial_session.long_term_memory
            if initial_session is not None
            and getattr(initial_session, "long_term_memory", None) is not None
            else None
        )
        self._session_factory = session_factory or self._build_default_session
        self._initial_session = initial_session
        self._initial_session_id: str | None = None
        self._records: dict[str, dict[str, Any]] = {}
        self._sessions: dict[str, Any] = {}
        self._active_conversation_id: str | None = None
        self._running_conversation_id: str | None = None
        self._pending_conversation_id: str | None = None
        self._pending_approval: PendingApproval | None = None
        self._approval_response: bool | None = None
        self._worker: threading.Thread | None = None
        self._load_records()

    def _build_default_session(self) -> AgentSession:
        agent = build_agent(approval_callback=self.approval_callback)
        return AgentSession(
            agent,
            context_manager=ContextManager(max_tokens=8000),
            long_term_memory=self._require_memory(),
        )

    def _load_records(self) -> None:
        with self._condition:
            for record in self._list_initial_records_locked():
                if record.get("status") in {"running", "waiting_approval"}:
                    record["status"] = "interrupted"
                    record["last_error"] = "Task was interrupted by backend restart."
                    record["updated_at"] = _utc_now()
                    self._save_record_locked(record)
                self._records[record["id"]] = record

            if not self._records:
                record = self._new_record_locked(title="New conversation")
                if self._initial_session is not None:
                    record["session_state"] = _export_session_state(
                        self._initial_session, record["session_state"]
                    )
                    record["legacy_snapshot"] = False
                    self._sessions[record["id"]] = self._initial_session
                    self._initial_session_id = record["id"]
                self._create_record_locked(record)
                self._records[record["id"]] = record

            newest = sorted(
                self._records.values(),
                key=lambda item: item.get("updated_at") or item.get("created_at") or "",
                reverse=True,
            )
            self._active_conversation_id = newest[0]["id"] if newest else None

    def _new_record_locked(self, title: str | None = None) -> dict[str, Any]:
        now = _utc_now()
        return {
            "schema_version": CONVERSATION_SCHEMA_VERSION,
            "id": str(uuid.uuid4()),
            "title": (title or "New conversation").strip() or "New conversation",
            "created_at": now,
            "updated_at": now,
            "status": "idle",
            "display_messages": [],
            "session_state": _blank_session_state(),
            "selected_skills": [],
            "terminal_outputs": [],
            "last_error": None,
            "final_answer": None,
            "summary": "",
            "trace_text": "No task trace yet.",
            "report_text": "No task report yet.",
            "changes_text": "No recent Agent changes.",
            "context_overview": "Agent session has not started yet.",
            "context_detail": "Agent session has not started yet.",
            "tool_outputs": [],
            "has_changes": False,
            "legacy_snapshot": False,
            "_messages_loaded": True,
        }

    def _list_initial_records_locked(self) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for summary in self.repository.list_conversations():
            if self.repository.backend_name == "json":
                record = self._legacy_from_repository_record(
                    self.repository.get_conversation(summary.id)
                )
            else:
                record = self._legacy_from_summary(summary)
            records.append(record)
        return records

    def _legacy_from_summary(self, summary: ConversationSummary) -> dict[str, Any]:
        record = summary_to_legacy_dict(summary)
        record.update(self._load_runtime_state(summary.id))
        record["_messages_loaded"] = False
        return record

    def _legacy_from_repository_record(self, record: ConversationRecord) -> dict[str, Any]:
        payload = record_to_legacy_dict(record)
        payload.update(self._load_runtime_state(record.id))
        payload["_messages_loaded"] = record.session_state is not None
        return payload

    def _load_runtime_state(self, conversation_id: str) -> dict[str, Any]:
        if self._runtime_store is None:
            return {}
        return self._runtime_store.load(conversation_id)

    def _runtime_state_from_record(self, record: dict[str, Any]) -> dict[str, Any]:
        return {key: record[key] for key in RUNTIME_KEYS if key in record}

    def _repository_record_from_record(self, record: dict[str, Any]) -> ConversationRecord:
        return ConversationRecord(
            id=str(record["id"]),
            title=str(record.get("title") or "New conversation"),
            status=str(record.get("status") or "idle"),
            created_at=str(record.get("created_at") or _utc_now()),
            updated_at=str(record.get("updated_at") or record.get("created_at") or _utc_now()),
            last_active_at=record.get("last_active_at"),
            revision=int(record.get("revision") or 0),
            legacy_snapshot=bool(record.get("legacy_snapshot")),
            session_state=record.get("session_state"),
            runtime_state=self._runtime_state_from_record(record),
        )

    def _create_record_locked(self, record: dict[str, Any]) -> None:
        created = self.repository.create_conversation(self._repository_record_from_record(record))
        record.update(self._legacy_from_repository_record(created))
        if self._runtime_store is not None:
            self._runtime_store.save(record["id"], self._runtime_state_from_record(record))

    def _save_record_locked(self, record: dict[str, Any]) -> None:
        state = record.get("session_state")
        if state is None and not record.get("legacy_snapshot"):
            loaded = self.repository.get_conversation(record["id"])
            state = loaded.session_state or _blank_session_state()
            record["session_state"] = state
            record["_messages_loaded"] = True
        saved = self.repository.save_session_state(
            str(record["id"]),
            int(record.get("revision") or 0),
            state or _blank_session_state(),
            title=str(record.get("title") or "New conversation"),
            status=str(record.get("status") or "idle"),
            updated_at=str(record.get("updated_at") or _utc_now()),
            last_active_at=record.get("last_active_at"),
            runtime_state=self._runtime_state_from_record(record),
        )
        runtime = self._runtime_state_from_record(record)
        record.update(self._legacy_from_repository_record(saved))
        record.update(runtime)
        if self._runtime_store is not None:
            self._runtime_store.save(record["id"], runtime)

    def _load_full_record_locked(self, conversation_id: str) -> dict[str, Any]:
        record = self._records.get(conversation_id)
        if record is not None and record.get("_messages_loaded"):
            return record
        loaded = self.repository.get_conversation(conversation_id)
        next_record = self._legacy_from_repository_record(loaded)
        if record is not None:
            next_record.update(self._runtime_state_from_record(record))
        self._records[conversation_id] = next_record
        return next_record

    def _get_record_locked(self, conversation_id: str) -> dict[str, Any] | None:
        return self._records.get(conversation_id)

    def _get_session_locked(self, conversation_id: str) -> Any:
        session = self._sessions.get(conversation_id)
        if session is not None:
            return session

        record = self._load_full_record_locked(conversation_id)
        if record.get("legacy_snapshot") and not record.get("session_state"):
            raise ConversationStoreError(
                "legacy snapshot does not contain recoverable AgentSession state"
            )

        session = self._session_factory()
        _restore_session_state(session, record.get("session_state"))
        self._sessions[conversation_id] = session
        return session

    def _workspace_task_locked(self, record: dict[str, Any]) -> WorkspaceTask:
        has_pending = (
            self._pending_conversation_id == record["id"] and self._pending_approval is not None
        )
        return WorkspaceTask(
            id=record["id"],
            title=record.get("title") or "New conversation",
            status=record.get("status", "idle"),
            created_at=record.get("created_at") or "",
            updated_at=record.get("updated_at") or "",
            summary=record.get("summary") or "",
            unread=False,
            has_pending_approval=has_pending,
            has_changes=bool(record.get("has_changes")),
            selected_skills=list(record.get("selected_skills") or []),
            legacy_snapshot=bool(record.get("legacy_snapshot")),
        )

    def _display_messages_locked(self, record: dict[str, Any]) -> list[DisplayMessage]:
        if self.repository.backend_name == "mysql":
            session = self._sessions.get(record["id"])
            state = (
                _export_session_state(session)
                if session is not None
                else record.get("session_state")
            )
            return self._display_messages_from_state(record["id"], state, record)

        messages: list[DisplayMessage] = []
        for item in record.get("display_messages") or []:
            if isinstance(item, dict):
                try:
                    messages.append(DisplayMessage.model_validate(item))
                except Exception:
                    continue
        return messages

    def _display_messages_from_state(
        self,
        conversation_id: str,
        state: dict[str, Any] | None,
        record: dict[str, Any],
    ) -> list[DisplayMessage]:
        raw_messages = state.get("messages") if isinstance(state, dict) else []
        if not isinstance(raw_messages, list):
            return []
        created_at = str(record.get("updated_at") or record.get("created_at") or "")
        messages: list[DisplayMessage] = []
        for index, item in enumerate(raw_messages):
            if not isinstance(item, dict):
                continue
            role = item.get("role")
            content = item.get("content")
            if role not in {"user", "assistant"} or content is None:
                continue
            messages.append(
                DisplayMessage(
                    id=f"msg_{conversation_id}_{index}",
                    role=role,
                    content=str(content),
                    created_at=created_at,
                )
            )
        return messages

    def _terminal_entries_locked(self, record: dict[str, Any]) -> list[TerminalEntry]:
        entries: list[TerminalEntry] = []
        for item in record.get("terminal_outputs") or []:
            if isinstance(item, dict):
                try:
                    entries.append(TerminalEntry.model_validate(item))
                except Exception:
                    continue
            elif isinstance(item, TerminalEntry):
                entries.append(item)
        return entries[-MAX_TERMINAL_ITEMS:]

    def _tool_output_summaries_locked(self, conversation_id: str) -> list[ToolOutputSummary]:
        session = self._sessions.get(conversation_id)
        if session is None:
            return []
        trace = getattr(session, "last_trace", None)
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

    def _state_for_record_locked(self, record: dict[str, Any]) -> TaskStateResponse:
        conversation_id = record["id"]
        pending = (
            self._pending_approval if self._pending_conversation_id == conversation_id else None
        )
        tool_outputs = (
            self._tool_output_summaries_locked(conversation_id)
            if record.get("status") in {"running", "waiting_approval"}
            else []
        ) or [
            ToolOutputSummary.model_validate(item)
            for item in (record.get("tool_outputs") or [])
            if isinstance(item, dict)
        ]
        return TaskStateResponse(
            id=conversation_id,
            title=record.get("title"),
            status=record.get("status", "idle"),
            final_answer=record.get("final_answer"),
            error=record.get("last_error"),
            pending_approval=pending,
            tool_outputs=tool_outputs,
            updated_at=record.get("updated_at"),
            selected_skills=list(record.get("selected_skills") or []),
            display_messages=self._display_messages_locked(record),
            legacy_snapshot=bool(record.get("legacy_snapshot")),
        )

    def list_tasks(self) -> list[WorkspaceTask]:
        with self._condition:
            tasks = [self._workspace_task_locked(record) for record in self._records.values()]
        return sorted(tasks, key=lambda item: item.updated_at, reverse=True)

    def active_task_id(self) -> str | None:
        with self._condition:
            return self._active_conversation_id

    def create_task(self, title: str | None = None) -> WorkspaceTask:
        with self._condition:
            record = self._new_record_locked(title=title)
            self._create_record_locked(record)
            self._records[record["id"]] = record
            self._active_conversation_id = record["id"]
            return self._workspace_task_locked(record)

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        with self._condition:
            return self._records.get(task_id)

    def update_task(
        self,
        task_id: str,
        *,
        title: str | None = None,
        selected_skills: list[str] | None = None,
    ) -> WorkspaceTask | None:
        with self._condition:
            record = self._get_record_locked(task_id)
            if record is None:
                return None
            if title is not None:
                record["title"] = title.strip() or record.get("title") or "New conversation"
            if selected_skills is not None:
                record["selected_skills"] = list(dict.fromkeys(selected_skills))
            record["updated_at"] = _utc_now()
            self._save_record_locked(record)
            return self._workspace_task_locked(record)

    def delete_task(self, task_id: str) -> tuple[bool, str]:
        with self._condition:
            record = self._get_record_locked(task_id)
            if record is None:
                return False, "task not found"
            if record.get("status") in {"running", "waiting_approval"}:
                return False, "running or waiting approval tasks cannot be deleted"
            deleted = self.repository.delete_conversation(task_id)
            if not deleted:
                return False, "task not found"
            del self._records[task_id]
            self._sessions.pop(task_id, None)
            if self._runtime_store is not None:
                self._runtime_store.delete(task_id)
            if self._active_conversation_id == task_id:
                remaining = sorted(
                    self._records.values(),
                    key=lambda item: item.get("updated_at") or "",
                    reverse=True,
                )
                self._active_conversation_id = remaining[0]["id"] if remaining else None
            return True, "task deleted"

    def start_task(self, prompt: str) -> tuple[bool, str]:
        with self._condition:
            if self._active_conversation_id is None:
                self.create_task()
            return self._start_task_locked(self._active_conversation_id or "", prompt)

    def start_task_for(self, task_id: str, prompt: str) -> tuple[bool, str]:
        with self._condition:
            return self._start_task_locked(task_id, prompt)

    def _start_task_locked(self, task_id: str, prompt: str) -> tuple[bool, str]:
        record = self._get_record_locked(task_id)
        if record is None:
            return False, "task not found"
        if self._running_conversation_id is not None or self._pending_approval is not None:
            return False, "busy: current task is still running or waiting approval"
        if record.get("legacy_snapshot") and not record.get("session_state"):
            return False, "legacy snapshot cannot be resumed because it has no AgentSession state"

        clean_prompt = prompt.strip()
        if not clean_prompt:
            return False, "prompt is required"

        now = _utc_now()
        record["status"] = "running"
        record["last_error"] = None
        record["final_answer"] = None
        record["summary"] = summarize_text(clean_prompt, max_chars=160)
        if record.get("title") in {"New task", "New conversation", "鏂颁换鍔?"}:
            record["title"] = _task_title_from_prompt(clean_prompt)
        record["updated_at"] = now
        record.setdefault("display_messages", []).append(
            {
                "id": f"msg_{uuid.uuid4().hex[:10]}",
                "role": "user",
                "content": clean_prompt,
                "created_at": now,
            }
        )
        record["tool_outputs"] = []
        self._active_conversation_id = task_id
        self._running_conversation_id = task_id
        self._pending_conversation_id = None
        self._pending_approval = None
        self._approval_response = None
        self._save_record_locked(record)

        self._worker = threading.Thread(
            target=self._run_task,
            args=(task_id, clean_prompt),
            daemon=True,
        )
        self._worker.start()
        return True, "task started"

    def _run_task(self, task_id: str, prompt: str) -> None:
        try:
            with self._condition:
                session = self._get_session_locked(task_id)
            answer = session.ask(prompt)
        except Exception as exc:
            with self._condition:
                error = f"{type(exc).__name__}: {exc}"
                record = self._records.get(task_id)
                if record is not None:
                    record["status"] = "failed"
                    record["last_error"] = error
                    record["final_answer"] = None
                    record["updated_at"] = _utc_now()
                    self._append_terminal_locked(
                        record,
                        kind="error",
                        stream="stderr",
                        text=error,
                        status="failed",
                    )
                    self._snapshot_record_locked(task_id, record)
                    self._save_record_locked(record)
                self._clear_runtime_locked(task_id)
                self._condition.notify_all()
            return

        with self._condition:
            record = self._records.get(task_id)
            if record is not None:
                now = _utc_now()
                record["status"] = "completed"
                record["final_answer"] = answer
                record["last_error"] = None
                record["updated_at"] = now
                record["summary"] = summarize_text(answer or prompt, max_chars=160)
                record.setdefault("display_messages", []).append(
                    {
                        "id": f"msg_{uuid.uuid4().hex[:10]}",
                        "role": "assistant",
                        "content": answer,
                        "created_at": now,
                    }
                )
                self._snapshot_record_locked(task_id, record)
                self._save_record_locked(record)
            self._clear_runtime_locked(task_id)
            self._condition.notify_all()

    def _clear_runtime_locked(self, task_id: str) -> None:
        if self._running_conversation_id == task_id:
            self._running_conversation_id = None
        if self._pending_conversation_id == task_id:
            self._pending_conversation_id = None
            self._pending_approval = None
            self._approval_response = None

    def _append_terminal_locked(
        self,
        record: dict[str, Any],
        *,
        kind: str,
        stream: Literal["stdout", "stderr", "system"],
        text: Any,
        tool_name: str | None = None,
        status: str | None = None,
    ) -> None:
        entry = TerminalEntry(
            id=f"term_{uuid.uuid4().hex[:10]}",
            kind=kind,
            stream=stream,
            text=_terminal_text(text),
            tool_name=tool_name,
            status=status,
        )
        record.setdefault("terminal_outputs", []).append(entry.model_dump())
        record["terminal_outputs"] = record["terminal_outputs"][-MAX_TERMINAL_ITEMS:]

    def _snapshot_record_locked(self, task_id: str, record: dict[str, Any]) -> None:
        session = self._sessions.get(task_id)
        if session is None:
            return
        record["session_state"] = _export_session_state(session, record.get("session_state"))
        record["legacy_snapshot"] = False
        record["trace_text"] = self._call_session_text(
            session, "describe_trace", "No task trace yet."
        )
        record["report_text"] = self._call_session_text(
            session, "generate_report", "No task report yet."
        )
        record["changes_text"] = self._call_session_text(
            session, "describe_changes", "No recent Agent changes."
        )
        record["context_overview"] = self._call_session_text(
            session,
            "describe_context",
            "Agent session has not started yet.",
        )
        record["context_detail"] = self._call_session_text(
            session,
            "describe_context_detail",
            "Agent session has not started yet.",
        )
        record["tool_outputs"] = [
            item.model_dump() for item in self._tool_output_summaries_locked(task_id)
        ]
        tracker = getattr(session, "change_tracker", None)
        record["has_changes"] = bool(getattr(tracker, "last_changes", ()))
        record["terminal_outputs"] = [
            item.model_dump() for item in self._terminal_entries_from_trace_locked(record, session)
        ]

    def _call_session_text(self, session: Any, method_name: str, fallback: str) -> str:
        method = getattr(session, method_name, None)
        if not callable(method):
            return fallback
        try:
            return str(method())
        except Exception as exc:
            return f"{fallback}\n{type(exc).__name__}: {exc}"

    def _terminal_entries_from_trace_locked(
        self, record: dict[str, Any], session: Any
    ) -> list[TerminalEntry]:
        entries = [
            entry
            for entry in self._terminal_entries_locked(record)
            if entry.kind in {"approval", "error", "rollback"}
        ]
        trace = getattr(session, "last_trace", None)
        if trace is None:
            return entries[-MAX_TERMINAL_ITEMS:]
        for index, event in enumerate(trace.events, start=1):
            if event.kind != "tool_result" or not event.result_summary:
                continue
            stream: Literal["stdout", "stderr"] = (
                "stderr" if event.status in {"failed", "pytest_failed", "canceled"} else "stdout"
            )
            entries.append(
                TerminalEntry(
                    id=f"term_{record['id']}_{index}",
                    kind="tool_result",
                    stream=stream,
                    text=_terminal_text(event.result_summary),
                    tool_name=event.tool_name,
                    status=event.status,
                )
            )
        return entries[-MAX_TERMINAL_ITEMS:]

    def approval_callback(self, tool_name: str, args: dict[str, Any]) -> bool:
        if tool_name not in APPROVAL_REQUIRED_TOOLS:
            return True

        pending = PendingApproval(
            id=f"approval_{uuid.uuid4().hex[:12]}",
            tool_name=tool_name,
            args_summary=summarize_args(args, max_chars=800),
        )
        with self._condition:
            conversation_id = self._running_conversation_id
            if conversation_id is None or conversation_id not in self._records:
                return False
            record = self._records[conversation_id]
            record["status"] = "waiting_approval"
            record["updated_at"] = _utc_now()
            self._pending_conversation_id = conversation_id
            self._pending_approval = pending
            self._approval_response = None
            self._append_terminal_locked(
                record,
                kind="approval",
                stream="system",
                text=f"Approval required for {tool_name}: {pending.args_summary}",
                tool_name=tool_name,
                status="waiting_approval",
            )
            self._save_record_locked(record)
            self._condition.notify_all()
            while self._approval_response is None:
                self._condition.wait()
            approved = bool(self._approval_response)
            self._append_terminal_locked(
                record,
                kind="approval",
                stream="system",
                text=f"Approval {'allowed' if approved else 'rejected'} for {tool_name}",
                tool_name=tool_name,
                status="approved" if approved else "rejected",
            )
            self._pending_approval = None
            self._pending_conversation_id = None
            self._approval_response = None
            record["status"] = "running"
            record["updated_at"] = _utc_now()
            self._save_record_locked(record)
            self._condition.notify_all()
            return approved

    def submit_approval(self, approved: bool) -> bool:
        with self._condition:
            if self._pending_conversation_id is None or self._pending_approval is None:
                return False
            self._approval_response = approved
            self._condition.notify_all()
            return True

    def submit_task_approval(self, task_id: str, approved: bool) -> bool:
        with self._condition:
            if self._pending_conversation_id != task_id or self._pending_approval is None:
                return False
        return self.submit_approval(approved)

    def get_task_state(self) -> TaskStateResponse:
        with self._condition:
            if self._active_conversation_id is None:
                record = self._new_record_locked(title="New conversation")
                self._create_record_locked(record)
                self._records[record["id"]] = record
                self._active_conversation_id = record["id"]
            return self._state_for_record_locked(self._records[self._active_conversation_id])

    def get_task_state_for(self, task_id: str) -> TaskStateResponse | None:
        with self._condition:
            record = self._get_record_locked(task_id)
            if record is None:
                return None
            if self.repository.backend_name == "mysql":
                record = self._load_full_record_locked(task_id)
            self._active_conversation_id = task_id
            return self._state_for_record_locked(record)

    def describe_trace(self, task_id: str | None = None) -> str:
        return self._record_text(task_id, "trace_text", "No task trace yet.", "describe_trace")

    def generate_report(self, task_id: str | None = None) -> str:
        return self._record_text(task_id, "report_text", "No task report yet.", "generate_report")

    def describe_context(self, task_id: str | None = None) -> str:
        return self._record_text(
            task_id, "context_overview", "Agent session has not started yet.", "describe_context"
        )

    def describe_context_detail(self, task_id: str | None = None) -> str:
        return self._record_text(
            task_id,
            "context_detail",
            "Agent session has not started yet.",
            "describe_context_detail",
        )

    def describe_changes(self, task_id: str | None = None) -> str:
        return self._record_text(
            task_id, "changes_text", "No recent Agent changes.", "describe_changes"
        )

    def _record_text(
        self, task_id: str | None, field_name: str, fallback: str, live_method: str
    ) -> str:
        with self._condition:
            conversation_id = task_id or self._active_conversation_id
            record = self._records.get(conversation_id or "")
            if record is None:
                return fallback
            session = self._sessions.get(record["id"])
            if record.get("status") in {"running", "waiting_approval"} and session is not None:
                return self._call_session_text(session, live_method, fallback)
            return str(record.get(field_name) or fallback)

    def terminal_entries(self, task_id: str | None = None) -> list[TerminalEntry]:
        with self._condition:
            record = self._records.get(task_id or self._active_conversation_id or "")
            if record is None:
                return []
            return self._terminal_entries_locked(record)

    def rollback(self) -> str:
        with self._condition:
            conversation_id = self._active_conversation_id
            record = self._records.get(conversation_id or "")
            session = self._sessions.get(conversation_id or "")
            if record is None or session is None:
                return "No Agent session is available for rollback."
        text = str(session.rollback())
        with self._condition:
            record = self._records.get(conversation_id or "")
            if record is not None:
                record["changes_text"] = self._call_session_text(
                    session, "describe_changes", "No recent Agent changes."
                )
                tracker = getattr(session, "change_tracker", None)
                record["has_changes"] = bool(getattr(tracker, "last_changes", ()))
                self._append_terminal_locked(
                    record, kind="rollback", stream="system", text=text, status="ok"
                )
                record["updated_at"] = _utc_now()
                self._save_record_locked(record)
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
