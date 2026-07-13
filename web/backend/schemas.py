"""Pydantic models for the local Web UI API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


TaskStatus = Literal[
    "idle",
    "running",
    "waiting_approval",
    "completed",
    "failed",
    "interrupted",
]


class TaskRequest(BaseModel):
    prompt: str = Field(..., min_length=1)


class TaskStartResponse(BaseModel):
    status: TaskStatus | Literal["busy"]
    message: str
    task_id: str | None = None


class ApprovalRequest(BaseModel):
    approved: bool


class ApprovalResponse(BaseModel):
    accepted: bool
    message: str


class PendingApproval(BaseModel):
    id: str
    tool_name: str
    args_summary: str


class ToolOutputSummary(BaseModel):
    tool_name: str
    status: str
    result_summary: str


class DisplayMessage(BaseModel):
    id: str
    role: Literal["user", "assistant", "system", "error"]
    content: str
    created_at: str


class TaskStateResponse(BaseModel):
    id: str | None = None
    title: str | None = None
    status: TaskStatus
    final_answer: str | None = None
    error: str | None = None
    pending_approval: PendingApproval | None = None
    tool_outputs: list[ToolOutputSummary] = Field(default_factory=list)
    updated_at: str | None = None
    selected_skills: list[str] = Field(default_factory=list)
    display_messages: list[DisplayMessage] = Field(default_factory=list)
    legacy_snapshot: bool = False


class WorkspaceTask(BaseModel):
    id: str
    title: str
    status: TaskStatus
    created_at: str
    updated_at: str
    summary: str = ""
    unread: bool = False
    has_pending_approval: bool = False
    has_changes: bool = False
    selected_skills: list[str] = Field(default_factory=list)
    legacy_snapshot: bool = False


class TaskListResponse(BaseModel):
    active_task_id: str | None = None
    items: list[WorkspaceTask] = Field(default_factory=list)


class TaskCreateRequest(BaseModel):
    title: str | None = None


class TaskUpdateRequest(BaseModel):
    title: str | None = None
    selected_skills: list[str] | None = None


class TaskSkillsUpdateRequest(BaseModel):
    selected_skills: list[str] = Field(default_factory=list)


class TaskRunRequest(BaseModel):
    prompt: str = Field(..., min_length=1)


class TextResponse(BaseModel):
    text: str


class ContextResponse(BaseModel):
    overview: str
    detail: str


class MemoryCreateRequest(BaseModel):
    text: str = Field(..., min_length=1)
    tags: list[str] = Field(default_factory=list)


class MemoryListResponse(BaseModel):
    items: list[dict[str, Any]]


class MemoryDeleteResponse(BaseModel):
    deleted: bool
    message: str


class MemoryClearResponse(BaseModel):
    deleted_count: int
    message: str


class TerminalEntry(BaseModel):
    id: str
    kind: str
    stream: Literal["stdout", "stderr", "system"] = "stdout"
    text: str
    tool_name: str | None = None
    status: str | None = None


class TerminalResponse(BaseModel):
    items: list[TerminalEntry] = Field(default_factory=list)
    truncated: bool = False
    max_items: int = 200


class RollbackResponse(BaseModel):
    text: str


class SkillRecord(BaseModel):
    slug: str
    title: str
    content: str = ""
    updated_at: str | None = None


class SkillListResponse(BaseModel):
    items: list[SkillRecord] = Field(default_factory=list)


class SkillCreateRequest(BaseModel):
    slug: str = Field(..., min_length=1, max_length=64)
    title: str | None = None
    content: str = Field(default="", max_length=20000)


class SkillUpdateRequest(BaseModel):
    title: str | None = None
    content: str | None = Field(default=None, max_length=20000)
