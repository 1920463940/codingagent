"""FastAPI app for the local Web UI Lite."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from coding_agent.database.health import check_database_health
from coding_agent.repositories import (
    ConversationAlreadyExistsError,
    ConversationConflictError,
    ConversationMigrationError,
    ConversationNotFoundError,
    ConversationStorageUnavailableError,
)
from coding_agent.version import VERSION, api_version
from memory import MemoryStoreError
from web.backend.conversation_store import ConversationStoreError
from web.backend.schemas import (
    ApprovalRequest,
    ApprovalResponse,
    ContextResponse,
    MemoryClearResponse,
    MemoryCreateRequest,
    MemoryDeleteResponse,
    MemoryListResponse,
    RollbackResponse,
    SkillCreateRequest,
    SkillListResponse,
    SkillUpdateRequest,
    TaskCreateRequest,
    TaskListResponse,
    TaskRequest,
    TaskSkillsUpdateRequest,
    TaskStartResponse,
    TaskStateResponse,
    TaskUpdateRequest,
    TerminalResponse,
    TextResponse,
)
from web.backend.skills import SkillStore, SkillStoreError
from web.backend.web_session import WebSessionAdapter

ALLOWED_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")


def create_app(
    adapter: WebSessionAdapter | None = None,
    memory_path: str | Path | None = None,
    data_root: str | Path | None = None,
    skills_root: str | Path | None = None,
    adapter_factory: Callable[[], WebSessionAdapter] | None = None,
    static_dir: str | Path | None = None,
    serve_frontend: bool = False,
    database_health_checker: Callable[[], dict] | None = None,
) -> FastAPI:
    """Create the API app.

    Tests can inject an adapter with fake LLM/tools and a temporary memory path.
    The module-level app lazily creates the real adapter on first non-health use.
    """

    app = FastAPI(title="Mini Coding Agent Web UI", version=VERSION)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(ALLOWED_ORIGINS),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    holder: dict[str, WebSessionAdapter | None] = {"adapter": adapter}
    skill_store = SkillStore(skills_root or ".agents/skills")
    db_health = database_health_checker or check_database_health

    @app.exception_handler(ConversationNotFoundError)
    def conversation_not_found(_request, _exc) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "task not found"})

    @app.exception_handler(ConversationAlreadyExistsError)
    @app.exception_handler(ConversationConflictError)
    def conversation_conflict(_request, _exc) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": "conversation conflict"})

    @app.exception_handler(ConversationStorageUnavailableError)
    def conversation_unavailable(_request, _exc) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": "conversation store unavailable"})

    @app.exception_handler(ConversationMigrationError)
    @app.exception_handler(ConversationStoreError)
    def conversation_bad_request(_request, _exc) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": "invalid conversation data"})

    def get_adapter() -> WebSessionAdapter:
        if holder["adapter"] is None:
            effective_data_root = data_root
            if effective_data_root is None and memory_path is not None:
                effective_data_root = Path(memory_path).parent / ".web-data"
            holder["adapter"] = (
                adapter_factory()
                if adapter_factory is not None
                else WebSessionAdapter(memory_path=memory_path, data_root=effective_data_root)
            )
        assert holder["adapter"] is not None
        return holder["adapter"]

    def memory_call(fn):
        try:
            return fn()
        except MemoryStoreError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    def skill_call(fn):
        try:
            return fn()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except SkillStoreError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/health")
    def health() -> dict:
        database = db_health()
        status = "ok" if database.get("status") == "healthy" else "degraded"
        return {"status": status, "version": api_version(), "database": database}

    @app.get("/api/task", response_model=TaskStateResponse)
    def get_task() -> TaskStateResponse:
        return get_adapter().get_task_state()

    @app.post("/api/task", response_model=TaskStartResponse)
    def post_task(request: TaskRequest) -> TaskStartResponse:
        current = get_adapter()
        started = current.start_task(request.prompt)
        if not started:
            raise HTTPException(
                status_code=409, detail="busy: current task is still running or waiting approval"
            )
        return TaskStartResponse(
            status="running", message="task started", task_id=current.active_task_id()
        )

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

    @app.post("/api/rollback", response_model=RollbackResponse)
    def post_rollback() -> RollbackResponse:
        return RollbackResponse(text=get_adapter().rollback())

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
        return MemoryListResponse(
            items=memory_call(lambda: get_adapter().semantic_search_memory(q))
        )

    @app.delete("/api/memory/{memory_id}", response_model=MemoryDeleteResponse)
    def delete_memory(memory_id: str) -> MemoryDeleteResponse:
        deleted = memory_call(lambda: get_adapter().delete_memory(memory_id))
        if not deleted:
            raise HTTPException(status_code=404, detail=f"memory not found: {memory_id}")
        return MemoryDeleteResponse(deleted=True, message=f"deleted {memory_id}")

    @app.delete("/api/memory", response_model=MemoryClearResponse)
    def clear_memory() -> MemoryClearResponse:
        count = memory_call(lambda: get_adapter().clear_memories())
        return MemoryClearResponse(deleted_count=count, message=f"deleted {count} memories")

    @app.get("/api/tasks", response_model=TaskListResponse)
    def list_tasks() -> TaskListResponse:
        current = get_adapter()
        return TaskListResponse(active_task_id=current.active_task_id(), items=current.list_tasks())

    @app.post("/api/tasks", response_model=dict)
    def create_task(request: TaskCreateRequest) -> dict:
        return get_adapter().create_task(title=request.title).model_dump()

    @app.get("/api/tasks/{task_id}", response_model=TaskStateResponse)
    def get_task_by_id(task_id: str) -> TaskStateResponse:
        state = get_adapter().get_task_state_for(task_id)
        if state is None:
            raise HTTPException(status_code=404, detail=f"task not found: {task_id}")
        return state

    @app.patch("/api/tasks/{task_id}", response_model=dict)
    def update_task(task_id: str, request: TaskUpdateRequest) -> dict:
        updated = get_adapter().update_task(
            task_id,
            title=request.title,
            selected_skills=request.selected_skills,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail=f"task not found: {task_id}")
        return updated.model_dump()

    @app.put("/api/tasks/{task_id}/skills", response_model=dict)
    def put_task_skills(task_id: str, request: TaskSkillsUpdateRequest) -> dict:
        updated = get_adapter().update_task(
            task_id,
            selected_skills=request.selected_skills,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail=f"task not found: {task_id}")
        return updated.model_dump()

    @app.delete("/api/tasks/{task_id}", response_model=dict)
    def delete_task(task_id: str) -> dict:
        deleted, message = get_adapter().delete_task(task_id)
        if not deleted and message == "task not found":
            raise HTTPException(status_code=404, detail=message)
        if not deleted:
            raise HTTPException(status_code=409, detail=message)
        return {"deleted": True, "message": message}

    @app.post("/api/tasks/{task_id}/run", response_model=TaskStartResponse)
    def run_task(task_id: str, request: TaskRequest) -> TaskStartResponse:
        if get_adapter().get_task(task_id) is None:
            raise HTTPException(status_code=404, detail=f"task not found: {task_id}")
        started = get_adapter().start_task_for(task_id, request.prompt)
        if not started:
            raise HTTPException(
                status_code=409, detail="busy: current task is still running or waiting approval"
            )
        return TaskStartResponse(status="running", message="task started", task_id=task_id)

    @app.get("/api/tasks/{task_id}/status", response_model=TaskStateResponse)
    def get_task_status(task_id: str) -> TaskStateResponse:
        return get_task_by_id(task_id)

    @app.get("/api/tasks/{task_id}/trace", response_model=TextResponse)
    def get_task_trace(task_id: str) -> TextResponse:
        if get_adapter().get_task(task_id) is None:
            raise HTTPException(status_code=404, detail=f"task not found: {task_id}")
        return TextResponse(text=get_adapter().describe_trace(task_id))

    @app.get("/api/tasks/{task_id}/changes", response_model=TextResponse)
    def get_task_changes(task_id: str) -> TextResponse:
        if get_adapter().get_task(task_id) is None:
            raise HTTPException(status_code=404, detail=f"task not found: {task_id}")
        return TextResponse(text=get_adapter().describe_changes(task_id))

    @app.get("/api/tasks/{task_id}/context", response_model=ContextResponse)
    def get_task_context(task_id: str) -> ContextResponse:
        if get_adapter().get_task(task_id) is None:
            raise HTTPException(status_code=404, detail=f"task not found: {task_id}")
        current = get_adapter()
        return ContextResponse(
            overview=current.describe_context(task_id),
            detail=current.describe_context_detail(task_id),
        )

    @app.get("/api/tasks/{task_id}/report", response_model=TextResponse)
    def get_task_report(task_id: str) -> TextResponse:
        if get_adapter().get_task(task_id) is None:
            raise HTTPException(status_code=404, detail=f"task not found: {task_id}")
        return TextResponse(text=get_adapter().generate_report(task_id))

    @app.get("/api/tasks/{task_id}/terminal", response_model=TerminalResponse)
    def get_task_terminal(task_id: str) -> TerminalResponse:
        if get_adapter().get_task(task_id) is None:
            raise HTTPException(status_code=404, detail=f"task not found: {task_id}")
        return TerminalResponse(items=get_adapter().terminal_entries(task_id), max_items=200)

    @app.post("/api/tasks/{task_id}/approval", response_model=ApprovalResponse)
    def post_task_approval(task_id: str, request: ApprovalRequest) -> ApprovalResponse:
        accepted = get_adapter().submit_task_approval(task_id, request.approved)
        if not accepted:
            raise HTTPException(
                status_code=400, detail="no pending approval to resolve for this task"
            )
        return ApprovalResponse(accepted=True, message="approval submitted")

    @app.get("/api/terminal", response_model=TerminalResponse)
    def get_terminal() -> TerminalResponse:
        return TerminalResponse(items=get_adapter().terminal_entries(), max_items=200)

    @app.get("/api/skills", response_model=SkillListResponse)
    def list_skills(q: str = "") -> SkillListResponse:
        return SkillListResponse(items=skill_call(lambda: skill_store.list_skills(q)))

    @app.post("/api/skills", response_model=dict)
    def create_skill(request: SkillCreateRequest) -> dict:
        return skill_call(
            lambda: skill_store.create_skill(
                slug=request.slug,
                title=request.title,
                content=request.content,
            ).model_dump()
        )

    @app.get("/api/skills/{slug}", response_model=dict)
    def get_skill(slug: str) -> dict:
        return skill_call(lambda: skill_store.get_skill(slug).model_dump())

    @app.patch("/api/skills/{slug}", response_model=dict)
    def update_skill(slug: str, request: SkillUpdateRequest) -> dict:
        return skill_call(
            lambda: skill_store.update_skill(
                slug,
                title=request.title,
                content=request.content,
            ).model_dump()
        )

    @app.delete("/api/skills/{slug}", response_model=dict)
    def delete_skill(slug: str) -> dict:
        deleted = skill_call(lambda: skill_store.delete_skill(slug))
        if not deleted:
            raise HTTPException(status_code=404, detail=f"skill not found: {slug}")
        return {"deleted": True, "message": f"deleted {slug}"}

    if serve_frontend:
        frontend_root = Path(
            static_dir or Path(__file__).resolve().parents[1] / "frontend" / "dist"
        ).resolve()
        assets_dir = frontend_root / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa_fallback(full_path: str) -> FileResponse:
            if full_path == "api" or full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="api route not found")
            index_path = frontend_root / "index.html"
            if not index_path.exists():
                raise HTTPException(
                    status_code=404, detail=f"frontend build not found: {index_path}"
                )
            return FileResponse(index_path)

    return app


app = create_app()
