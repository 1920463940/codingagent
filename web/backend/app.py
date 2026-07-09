"""FastAPI app for the local Web UI Lite."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from memory import MemoryStoreError
from web.backend.schemas import (
    ApprovalRequest,
    ApprovalResponse,
    ContextResponse,
    MemoryCreateRequest,
    MemoryDeleteResponse,
    MemoryListResponse,
    TaskRequest,
    TaskStartResponse,
    TaskStateResponse,
    TextResponse,
)
from web.backend.web_session import WebSessionAdapter

ALLOWED_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")


def create_app(
    adapter: WebSessionAdapter | None = None,
    memory_path: str | Path | None = None,
    adapter_factory: Callable[[], WebSessionAdapter] | None = None,
) -> FastAPI:
    """Create the API app.

    Tests can inject an adapter with fake LLM/tools and a temporary memory path.
    The module-level app lazily creates the real adapter on first non-health use.
    """

    app = FastAPI(title="Mini Coding Agent Web UI", version="1.10")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(ALLOWED_ORIGINS),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    holder: dict[str, WebSessionAdapter | None] = {"adapter": adapter}

    def get_adapter() -> WebSessionAdapter:
        if holder["adapter"] is None:
            holder["adapter"] = (
                adapter_factory()
                if adapter_factory is not None
                else WebSessionAdapter(memory_path=memory_path)
            )
        return holder["adapter"]

    def memory_call(fn):
        try:
            return fn()
        except MemoryStoreError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": "V1.10"}

    @app.get("/api/task", response_model=TaskStateResponse)
    def get_task() -> TaskStateResponse:
        return get_adapter().get_task_state()

    @app.post("/api/task", response_model=TaskStartResponse)
    def post_task(request: TaskRequest) -> TaskStartResponse:
        started = get_adapter().start_task(request.prompt)
        if not started:
            raise HTTPException(status_code=409, detail="busy: current task is still running or waiting approval")
        return TaskStartResponse(status="running", message="task started")

    @app.post("/api/approval", response_model=ApprovalResponse)
    def post_approval(request: ApprovalRequest) -> ApprovalResponse:
        accepted = get_adapter().submit_approval(request.approved)
        if not accepted:
            raise HTTPException(status_code=400, detail="no pending approval to resolve")
        return ApprovalResponse(accepted=True, message="approval submitted")

    @app.get("/api/trace", response_model=TextResponse)
    def get_trace() -> TextResponse:
        return TextResponse(text=get_adapter().describe_trace())

    @app.get("/api/report", response_model=TextResponse)
    def get_report() -> TextResponse:
        return TextResponse(text=get_adapter().generate_report())

    @app.get("/api/context", response_model=ContextResponse)
    def get_context() -> ContextResponse:
        current = get_adapter()
        return ContextResponse(
            overview=current.describe_context(),
            detail=current.describe_context_detail(),
        )

    @app.get("/api/changes", response_model=TextResponse)
    def get_changes() -> TextResponse:
        return TextResponse(text=get_adapter().describe_changes())

    @app.get("/api/memory", response_model=MemoryListResponse)
    def get_memory() -> MemoryListResponse:
        return MemoryListResponse(items=memory_call(lambda: get_adapter().list_memories()))

    @app.post("/api/memory", response_model=dict)
    def post_memory(request: MemoryCreateRequest) -> dict:
        return memory_call(lambda: get_adapter().add_memory(request.text, request.tags))

    @app.get("/api/memory/search", response_model=MemoryListResponse)
    def search_memory(q: str = "") -> MemoryListResponse:
        return MemoryListResponse(items=memory_call(lambda: get_adapter().search_memory(q)))

    @app.get("/api/memory/semantic-search", response_model=MemoryListResponse)
    def semantic_search_memory(q: str = "") -> MemoryListResponse:
        return MemoryListResponse(items=memory_call(lambda: get_adapter().semantic_search_memory(q)))

    @app.delete("/api/memory/{memory_id}", response_model=MemoryDeleteResponse)
    def delete_memory(memory_id: str) -> MemoryDeleteResponse:
        deleted = memory_call(lambda: get_adapter().delete_memory(memory_id))
        if not deleted:
            raise HTTPException(status_code=404, detail=f"memory not found: {memory_id}")
        return MemoryDeleteResponse(deleted=True, message=f"deleted {memory_id}")

    return app


app = create_app()
