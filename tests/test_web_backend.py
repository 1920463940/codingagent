import copy
import json
import threading
import time
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from agent import Agent
from context import ContextManager
from memory import VectorMemory
from session import AgentSession
from coding_agent.version import api_version
from web.backend.app import create_app
from web.backend.conversation_store import ConversationStore, ConversationStoreError
from web.backend.web_session import WebSessionAdapter


def tool_call(call_id, name, arguments):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


def answer(content):
    return SimpleNamespace(content=content, tool_calls=[])


class FakeLLM:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        return next(self.responses)


class HistoryLLM:
    def __init__(self):
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        users = [
            message.get("content")
            for message in kwargs["messages"]
            if isinstance(message, dict) and message.get("role") == "user"
        ]
        return answer("users=" + "|".join(str(item) for item in users))


class FakeTools:
    def __init__(self, events=None):
        self.calls = []
        self.events = events

    def to_schemas(self):
        return [{"type": "function"}]

    def invoke(self, name, args):
        self.calls.append((name, args))
        if self.events is not None:
            self.events.append(("invoke", name))
        return "ok"


class SlowSession:
    def __init__(self):
        self.release = threading.Event()
        self.last_trace = None
        self.long_term_memory = None

    def ask(self, prompt):
        self.release.wait(timeout=2)
        return f"done {prompt}"

    def describe_trace(self):
        return "trace"

    def generate_report(self):
        return "report"

    def describe_context(self):
        return "context"

    def describe_context_detail(self):
        return "context detail"

    def describe_changes(self):
        return "changes"


def make_adapter(tmp_path, responses=None, tools=None):
    callback_holder = {}
    llm = FakeLLM(responses or [answer("done")])
    tools = tools or FakeTools()

    def session_factory():
        agent = Agent(
            llm,
            tools,
            "system",
            approval_callback=lambda name, args: callback_holder["callback"](name, args),
        )
        return AgentSession(
            agent,
            context_manager=ContextManager(max_tokens=1000),
            long_term_memory=VectorMemory(path=tmp_path / "memories.json"),
        )

    adapter = WebSessionAdapter(
        session=session_factory(),
        session_factory=session_factory,
        data_root=tmp_path / ".web-data",
    )
    callback_holder["callback"] = adapter.approval_callback
    return adapter, llm, tools


def wait_for_status(client, expected, timeout=10.0, task_id=None):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        response = client.get(f"/api/tasks/{task_id}/status" if task_id else "/api/task")
        data = response.json()
        last = data.get("status")
        if last == expected:
            return data
        time.sleep(0.02)
    raise AssertionError(f"timed out waiting for {expected}, last status was {last}")


def test_health_task_context_trace_changes_and_report(tmp_path):
    adapter, _llm, _tools = make_adapter(tmp_path, responses=[answer("final answer")])
    client = TestClient(create_app(adapter=adapter))

    health = client.get("/api/health").json()
    assert health["status"] in {"ok", "degraded"}
    assert health["version"] == api_version()
    assert health["database"]["database_type"] == "mysql"
    assert client.get("/api/task").json()["status"] == "idle"
    assert client.post("/api/task", json={"prompt": "hello"}).status_code == 200

    task = wait_for_status(client, "completed")
    assert task["final_answer"] == "final answer"
    assert "hello" in client.get("/api/trace").json()["text"]
    assert "final answer" in client.get("/api/report").json()["text"]
    assert "overview" in client.get("/api/context").json()
    assert "text" in client.get("/api/changes").json()


def test_default_app_task_and_memory_do_not_require_llm_env(tmp_path):
    client = TestClient(create_app(memory_path=tmp_path / "memories.json"))

    assert client.get("/api/task").json()["status"] == "idle"
    created = client.post("/api/memory", json={"text": "local note"}).json()

    assert created["id"].startswith("mem_")
    assert client.get("/api/memory").json()["items"][0]["text"] == "local note"


def test_memory_crud_keyword_and_semantic_search_use_tmp_path(tmp_path):
    adapter, _llm, _tools = make_adapter(tmp_path)
    client = TestClient(create_app(adapter=adapter))

    assert client.get("/api/memory").json()["items"] == []
    created = client.post(
        "/api/memory",
        json={"text": "Fix add function bug", "tags": ["demo"]},
    ).json()

    assert created["id"].startswith("mem_")
    assert (tmp_path / "memories.json").exists()
    assert not (tmp_path / ".memory").exists()
    assert client.get("/api/memory").json()["items"][0]["id"] == created["id"]
    assert (
        client.get("/api/memory/search", params={"q": "ADD"}).json()["items"][0]["id"]
        == created["id"]
    )
    assert (
        client.get("/api/memory/semantic-search", params={"q": "addition bug"}).json()["items"][0][
            "id"
        ]
        == created["id"]
    )
    assert client.delete(f"/api/memory/{created['id']}").json()["deleted"] is True
    assert client.delete("/api/memory/missing").status_code == 404


def test_task_returns_busy_while_running(tmp_path):
    slow_session = SlowSession()
    adapter = WebSessionAdapter(session=slow_session, memory_path=tmp_path / "memories.json")
    client = TestClient(create_app(adapter=adapter))

    assert client.post("/api/task", json={"prompt": "first"}).status_code == 200
    response = client.post("/api/task", json={"prompt": "second"})

    assert response.status_code == 409
    assert "busy" in response.json()["detail"]
    slow_session.release.set()
    wait_for_status(client, "completed")


def test_approval_without_pending_returns_clear_error(tmp_path):
    adapter, _llm, _tools = make_adapter(tmp_path)
    client = TestClient(create_app(adapter=adapter))

    response = client.post("/api/approval", json={"approved": True})

    assert response.status_code == 400
    assert response.json()["detail"] == "no pending approval to resolve"


def test_waiting_approval_blocks_write_until_yes(tmp_path):
    events = []
    tools = FakeTools(events)
    adapter, _llm, tools = make_adapter(
        tmp_path,
        responses=[
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "write_file",
                        '{"path":"tests/web_tmp_write.txt","content":"hello"}',
                    )
                ],
            ),
            answer("saved"),
        ],
        tools=tools,
    )
    client = TestClient(create_app(adapter=adapter))

    assert client.post("/api/task", json={"prompt": "write"}).status_code == 200
    task = wait_for_status(client, "waiting_approval")

    assert task["pending_approval"]["tool_name"] == "write_file"
    assert tools.calls == []
    assert events == []
    busy = client.post("/api/task", json={"prompt": "second"})
    assert busy.status_code == 409

    assert client.post("/api/approval", json={"approved": True}).status_code == 200
    task = wait_for_status(client, "completed")

    assert task["final_answer"] == "saved"
    assert tools.calls == [("write_file", {"path": "tests/web_tmp_write.txt", "content": "hello"})]
    assert task["tool_outputs"][0]["tool_name"] == "write_file"


def test_rejected_approval_does_not_execute_write(tmp_path):
    tools = FakeTools()
    adapter, _llm, tools = make_adapter(
        tmp_path,
        responses=[
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "edit_file",
                        '{"path":"tests/web_tmp_write.txt","old":"a","new":"b"}',
                    )
                ],
            ),
        ],
        tools=tools,
    )
    client = TestClient(create_app(adapter=adapter))

    client.post("/api/task", json={"prompt": "edit"})
    wait_for_status(client, "waiting_approval")
    client.post("/api/approval", json={"approved": False})
    task = wait_for_status(client, "completed")

    assert tools.calls == []
    assert "edit_file" in task["final_answer"]


def test_task_history_terminal_and_task_scoped_snapshots(tmp_path):
    adapter, _llm, tools = make_adapter(
        tmp_path,
        responses=[
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "bash",
                        '{"command":"python -m pytest tests -q"}',
                    )
                ],
            ),
            answer("first answer"),
            answer("second answer"),
        ],
    )
    client = TestClient(create_app(adapter=adapter))

    first_id = client.get("/api/tasks").json()["active_task_id"]
    assert (
        client.post(f"/api/tasks/{first_id}/run", json={"prompt": "run tests"}).status_code == 200
    )
    first_state = wait_for_status(client, "completed")
    assert first_state["id"] == first_id
    assert tools.calls[0][0] == "bash"

    terminal = client.get(f"/api/tasks/{first_id}/terminal").json()["items"]
    assert terminal
    assert terminal[0]["tool_name"] == "bash"

    second = client.post("/api/tasks", json={"title": "second"}).json()
    second_id = second["id"]
    assert (
        client.post(f"/api/tasks/{second_id}/run", json={"prompt": "new task"}).status_code == 200
    )
    wait_for_status(client, "completed")

    first_trace = client.get(f"/api/tasks/{first_id}/trace").json()["text"]
    second_trace = client.get(f"/api/tasks/{second_id}/trace").json()["text"]
    assert "run tests" in first_trace
    assert "new task" in second_trace
    assert "new task" not in first_trace


def test_running_task_cannot_be_deleted(tmp_path):
    slow_session = SlowSession()
    adapter = WebSessionAdapter(session=slow_session, memory_path=tmp_path / "memories.json")
    client = TestClient(create_app(adapter=adapter))

    task_id = client.get("/api/tasks").json()["active_task_id"]
    assert client.post(f"/api/tasks/{task_id}/run", json={"prompt": "slow"}).status_code == 200

    response = client.delete(f"/api/tasks/{task_id}")
    assert response.status_code == 409
    assert "cannot be deleted" in response.json()["detail"]

    slow_session.release.set()
    wait_for_status(client, "completed")


def test_memory_clear_uses_tmp_path(tmp_path):
    adapter, _llm, _tools = make_adapter(tmp_path)
    client = TestClient(create_app(adapter=adapter))

    client.post("/api/memory", json={"text": "one"})
    client.post("/api/memory", json={"text": "two"})

    cleared = client.delete("/api/memory").json()
    assert cleared["deleted_count"] == 2
    assert client.get("/api/memory").json()["items"] == []


def test_skills_crud_is_limited_to_skill_root(tmp_path):
    adapter, _llm, _tools = make_adapter(tmp_path)
    skills_root = tmp_path / "skills"
    client = TestClient(create_app(adapter=adapter, skills_root=skills_root))

    created = client.post(
        "/api/skills",
        json={
            "slug": "demo-skill",
            "title": "Demo Skill",
            "content": "# Demo Skill\n\nUse concise edits.",
        },
    ).json()
    assert created["slug"] == "demo-skill"
    assert (skills_root / "demo-skill" / "SKILL.md").exists()

    listed = client.get("/api/skills", params={"q": "concise"}).json()["items"]
    assert [item["slug"] for item in listed] == ["demo-skill"]

    updated = client.patch(
        "/api/skills/demo-skill", json={"content": "# Demo Skill\n\nUpdated."}
    ).json()
    assert "Updated" in updated["content"]

    invalid = client.post("/api/skills", json={"slug": "../escape", "content": "bad"})
    assert invalid.status_code == 400

    assert client.delete("/api/skills/demo-skill").json()["deleted"] is True
    assert not (skills_root / "demo-skill" / "SKILL.md").exists()


def make_history_adapter(tmp_path, llm=None, tools=None):
    callback_holder = {}
    llm = llm or HistoryLLM()
    tools = tools or FakeTools()

    def session_factory():
        agent = Agent(
            llm,
            tools,
            "system",
            approval_callback=lambda name, args: callback_holder["callback"](name, args),
        )
        return AgentSession(
            agent,
            context_manager=ContextManager(max_tokens=1000),
            long_term_memory=VectorMemory(path=tmp_path / "memories.json"),
        )

    adapter = WebSessionAdapter(
        session=session_factory(),
        session_factory=session_factory,
        data_root=tmp_path / ".web-data",
    )
    callback_holder["callback"] = adapter.approval_callback
    return adapter, llm, tools


def test_conversations_have_independent_sessions_and_can_continue(tmp_path):
    adapter, _llm, _tools = make_history_adapter(tmp_path)
    client = TestClient(create_app(adapter=adapter))

    task_a = client.get("/api/tasks").json()["active_task_id"]
    assert client.post(f"/api/tasks/{task_a}/run", json={"prompt": "alpha"}).status_code == 200
    first_a = wait_for_status(client, "completed", task_id=task_a)
    assert first_a["final_answer"] == "users=alpha"

    task_b = client.post("/api/tasks", json={"title": "B"}).json()["id"]
    assert client.post(f"/api/tasks/{task_b}/run", json={"prompt": "beta"}).status_code == 200
    state_b = wait_for_status(client, "completed", task_id=task_b)
    assert state_b["final_answer"] == "users=beta"
    assert "alpha" not in state_b["final_answer"]

    assert id(adapter.manager._sessions[task_a]) != id(adapter.manager._sessions[task_b])

    assert client.post(f"/api/tasks/{task_a}/run", json={"prompt": "again"}).status_code == 200
    second_a = wait_for_status(client, "completed", task_id=task_a)
    assert second_a["final_answer"] == "users=alpha|again"
    assert "beta" not in second_a["final_answer"]


def test_conversation_state_recovers_after_backend_rebuild(tmp_path):
    adapter, _llm, _tools = make_history_adapter(tmp_path)
    client = TestClient(create_app(adapter=adapter))

    task_id = client.get("/api/tasks").json()["active_task_id"]
    assert client.post(f"/api/tasks/{task_id}/run", json={"prompt": "first"}).status_code == 200
    assert wait_for_status(client, "completed", task_id=task_id)["final_answer"] == "users=first"

    rebuilt, _rebuilt_llm, _rebuilt_tools = make_history_adapter(tmp_path)
    rebuilt_client = TestClient(create_app(adapter=rebuilt))

    assert (
        rebuilt_client.post(f"/api/tasks/{task_id}/run", json={"prompt": "second"}).status_code
        == 200
    )
    restored = wait_for_status(rebuilt_client, "completed", task_id=task_id)
    assert restored["final_answer"] == "users=first|second"


def test_agent_session_export_restore_keeps_tool_chain_and_summary_once():
    tools = FakeTools()
    agent = Agent(FakeLLM([]), tools, "system")
    session = AgentSession(agent, context_manager=ContextManager(max_tokens=1000))
    session.messages = [
        {"role": "system", "content": "system"},
        {"role": "system", "content": "History summary:\nold"},
        {"role": "user", "content": "use tool"},
        SimpleNamespace(
            content=None,
            tool_calls=[
                tool_call(
                    "call_1",
                    "bash",
                    '{"command":"python -m pytest tests -q"}',
                )
            ],
        ),
        {"role": "tool", "tool_call_id": "call_1", "content": "exit_code: 0"},
    ]

    state = session.export_state()
    restored = AgentSession(
        Agent(FakeLLM([]), tools, "system"), context_manager=ContextManager(max_tokens=1000)
    )
    restored.restore_state(state)
    restored.restore_state(restored.export_state())

    prompt_system_messages = [
        item
        for item in restored.messages
        if item.get("role") == "system"
        and not str(item.get("content", "")).startswith("History summary:")
    ]
    summary_messages = [
        item
        for item in restored.messages
        if item.get("role") == "system"
        and str(item.get("content", "")).startswith("History summary:")
    ]

    assert len(prompt_system_messages) == 1
    assert len(summary_messages) == 1
    assistant_message = next(item for item in restored.messages if item.get("role") == "assistant")
    assert assistant_message["tool_calls"][0]["id"] == "call_1"
    assert assistant_message["tool_calls"][0]["function"]["name"] == "bash"
    tool_message = next(item for item in restored.messages if item.get("role") == "tool")
    assert tool_message["tool_call_id"] == "call_1"


def test_skills_trace_and_terminal_are_isolated_by_conversation(tmp_path):
    adapter, _llm, tools = make_adapter(
        tmp_path,
        responses=[
            SimpleNamespace(
                content=None,
                tool_calls=[tool_call("1", "bash", '{"command":"python -m pytest tests -q"}')],
            ),
            answer("first"),
            answer("second"),
        ],
    )
    client = TestClient(create_app(adapter=adapter))

    task_a = client.get("/api/tasks").json()["active_task_id"]
    client.put(f"/api/tasks/{task_a}/skills", json={"selected_skills": ["demo-skill"]})
    assert client.post(f"/api/tasks/{task_a}/run", json={"prompt": "run tests"}).status_code == 200
    wait_for_status(client, "completed", task_id=task_a)

    task_b = client.post("/api/tasks", json={"title": "B"}).json()["id"]
    assert client.post(f"/api/tasks/{task_b}/run", json={"prompt": "plain"}).status_code == 200
    wait_for_status(client, "completed", task_id=task_b)

    assert client.get(f"/api/tasks/{task_a}/status").json()["selected_skills"] == ["demo-skill"]
    assert client.get(f"/api/tasks/{task_b}/status").json()["selected_skills"] == []
    assert "run tests" in client.get(f"/api/tasks/{task_a}/trace").json()["text"]
    assert "plain" not in client.get(f"/api/tasks/{task_a}/trace").json()["text"]
    assert client.get(f"/api/tasks/{task_a}/terminal").json()["items"][0]["tool_name"] == "bash"
    assert client.get(f"/api/tasks/{task_b}/terminal").json()["items"] == []
    assert tools.calls[0][0] == "bash"


def test_approval_is_bound_to_conversation_and_global_busy(tmp_path):
    tools = FakeTools()
    adapter, _llm, _tools = make_adapter(
        tmp_path,
        responses=[
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "write_file",
                        '{"path":"tests/web_tmp_write.txt","content":"hello"}',
                    )
                ],
            ),
            answer("saved"),
        ],
        tools=tools,
    )
    client = TestClient(create_app(adapter=adapter))

    task_a = client.get("/api/tasks").json()["active_task_id"]
    task_b = client.post("/api/tasks", json={"title": "B"}).json()["id"]

    assert client.post(f"/api/tasks/{task_a}/run", json={"prompt": "write"}).status_code == 200
    wait_for_status(client, "waiting_approval", task_id=task_a)

    busy = client.post(f"/api/tasks/{task_b}/run", json={"prompt": "other"})
    assert busy.status_code == 409
    wrong_approval = client.post(f"/api/tasks/{task_b}/approval", json={"approved": True})
    assert wrong_approval.status_code == 400
    assert tools.calls == []

    assert client.post(f"/api/tasks/{task_a}/approval", json={"approved": True}).status_code == 200
    wait_for_status(client, "completed", task_id=task_a)
    assert tools.calls == [("write_file", {"path": "tests/web_tmp_write.txt", "content": "hello"})]


def test_restart_marks_running_and_waiting_as_interrupted(tmp_path):
    store = ConversationStore(tmp_path / ".web-data")
    running_id = str(uuid.uuid4())
    waiting_id = str(uuid.uuid4())
    base = {
        "schema_version": 1,
        "title": "old",
        "created_at": "2026-07-13T00:00:00+00:00",
        "updated_at": "2026-07-13T00:00:00+00:00",
        "display_messages": [],
        "session_state": {"messages": [{"role": "system", "content": "system"}]},
        "selected_skills": [],
        "terminal_outputs": [],
    }
    store.save({**base, "id": running_id, "status": "running"})
    store.save({**base, "id": waiting_id, "status": "waiting_approval"})

    adapter, _llm, _tools = make_history_adapter(tmp_path)
    client = TestClient(create_app(adapter=adapter))

    assert client.get(f"/api/tasks/{running_id}/status").json()["status"] == "interrupted"
    assert client.get(f"/api/tasks/{waiting_id}/status").json()["status"] == "interrupted"
    assert (
        client.post(f"/api/tasks/{waiting_id}/approval", json={"approved": True}).status_code == 400
    )


def test_sensitive_values_are_not_persisted(tmp_path, monkeypatch):
    monkeypatch.setenv("CNB_TOKEN", "env-secret-token")
    adapter, _llm, _tools = make_adapter(
        tmp_path,
        responses=[answer("done with CNB_TOKEN=env-secret-token and Cookie: cookie-secret")],
    )
    client = TestClient(create_app(adapter=adapter))

    task_id = client.get("/api/tasks").json()["active_task_id"]
    prompt = "please keep API_KEY=super-secret-123 and Authorization: bearer-secret"
    assert client.post(f"/api/tasks/{task_id}/run", json={"prompt": prompt}).status_code == 200
    wait_for_status(client, "completed", task_id=task_id)

    payload = next((tmp_path / ".web-data" / "conversations").glob("*.json")).read_text(
        encoding="utf-8"
    )
    assert "super-secret-123" not in payload
    assert "env-secret-token" not in payload
    assert "bearer-secret" not in payload
    assert "cookie-secret" not in payload
    assert "<redacted>" in payload


def test_conversation_store_rejects_bad_paths_and_preserves_corrupt_json(tmp_path):
    store = ConversationStore(tmp_path / ".web-data")
    with pytest.raises(ConversationStoreError):
        store.load("../escape")

    conversation_id = str(uuid.uuid4())
    corrupt_path = tmp_path / ".web-data" / "conversations" / f"{conversation_id}.json"
    corrupt_path.write_text("{not json", encoding="utf-8")

    assert store.list_records() == []
    assert store.load_errors
    with pytest.raises(ConversationStoreError):
        store.save(
            {
                "id": conversation_id,
                "title": "replacement",
                "created_at": "2026-07-13T00:00:00+00:00",
                "updated_at": "2026-07-13T00:00:00+00:00",
                "status": "idle",
                "display_messages": [],
                "session_state": {"messages": [{"role": "system", "content": "system"}]},
                "selected_skills": [],
                "terminal_outputs": [],
            }
        )
    assert corrupt_path.read_text(encoding="utf-8") == "{not json"


def test_legacy_snapshot_can_be_viewed_but_not_resumed(tmp_path):
    store = ConversationStore(tmp_path / ".web-data")
    conversation_id = str(uuid.uuid4())
    store.save(
        {
            "id": conversation_id,
            "title": "legacy",
            "created_at": "2026-07-13T00:00:00+00:00",
            "updated_at": "2026-07-13T00:00:00+00:00",
            "status": "completed",
            "display_messages": [
                {
                    "id": "msg_old",
                    "role": "assistant",
                    "content": "old snapshot",
                    "created_at": "2026-07-13T00:00:00+00:00",
                }
            ],
            "session_state": None,
            "selected_skills": [],
            "terminal_outputs": [],
        }
    )
    adapter, _llm, _tools = make_history_adapter(tmp_path)
    client = TestClient(create_app(adapter=adapter))

    state = client.get(f"/api/tasks/{conversation_id}/status").json()
    assert state["legacy_snapshot"] is True
    assert state["display_messages"][0]["content"] == "old snapshot"
    assert (
        client.post(f"/api/tasks/{conversation_id}/run", json={"prompt": "continue"}).status_code
        == 409
    )


def test_production_static_frontend_routes_and_spa_fallback(tmp_path):
    adapter, _llm, _tools = make_adapter(tmp_path)
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<!doctype html><div id="root">app</div>', encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('ok')", encoding="utf-8")
    client = TestClient(create_app(adapter=adapter, static_dir=dist, serve_frontend=True))

    assert client.get("/").text.startswith("<!doctype html>")
    assert client.get("/workspace/conversations/demo").text.startswith("<!doctype html>")
    assert client.get("/assets/app.js").text == "console.log('ok')"

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.headers["content-type"].startswith("application/json")
    assert health.json()["version"] == api_version()
    assert "database" in health.json()

    missing_api = client.get("/api/not-found")
    assert missing_api.status_code == 404
    assert not missing_api.text.startswith("<!doctype html>")
