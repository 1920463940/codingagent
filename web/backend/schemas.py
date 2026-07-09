"""Pydantic models for the local Web UI API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


TaskStatus = Literal["idle", "running", "waiting_approval", "completed", "failed"]


class TaskRequest(BaseModel):
    prompt: str = Field(..., min_length=1)


class TaskStartResponse(BaseModel):
    status: TaskStatus | Literal["busy"]
    message: str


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


class TaskStateResponse(BaseModel):
    status: TaskStatus
    final_answer: str | None = None
    error: str | None = None
    pending_approval: PendingApproval | None = None
    tool_outputs: list[ToolOutputSummary] = Field(default_factory=list)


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
