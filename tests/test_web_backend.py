import copy
import threading
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient

from agent import Agent
from context import ContextManager
from memory import VectorMemory
from session import AgentSession
from web.backend.app import create_app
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
    agent = Agent(
        llm,
        tools,
        "system",
        approval_callback=lambda name, args: callback_holder["callback"](name, args),
    )
    session = AgentSession(
        agent,
        context_manager=ContextManager(max_tokens=1000),
        long_term_memory=VectorMemory(path=tmp_path / "memories.json"),
    )
    adapter = WebSessionAdapter(session=session)
    callback_holder["callback"] = adapter.approval_callback
    return adapter, llm, tools


def wait_for_status(client, expected, timeout=10.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        response = client.get("/api/task")
        data = response.json()
        last = data.get("status")
        if last == expected:
            return data
        time.sleep(0.02)
    raise AssertionError(f"timed out waiting for {expected}, last status was {last}")


def test_health_task_context_trace_changes_and_report(tmp_path):
    adapter, _llm, _tools = make_adapter(tmp_path, responses=[answer("final answer")])
    client = TestClient(create_app(adapter=adapter))

    assert client.get("/api/health").json() == {"status": "ok", "version": "V1.11"}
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
    assert client.get("/api/memory/search", params={"q": "ADD"}).json()["items"][0]["id"] == created["id"]
    assert client.get("/api/memory/semantic-search", params={"q": "addition bug"}).json()["items"][0]["id"] == created["id"]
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
    assert tools.calls == [
        ("write_file", {"path": "tests/web_tmp_write.txt", "content": "hello"})
    ]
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
    assert client.post(f"/api/tasks/{first_id}/run", json={"prompt": "run tests"}).status_code == 200
    first_state = wait_for_status(client, "completed")
    assert first_state["id"] == first_id
    assert tools.calls[0][0] == "bash"

    terminal = client.get(f"/api/tasks/{first_id}/terminal").json()["items"]
    assert terminal
    assert terminal[0]["tool_name"] == "bash"

    second = client.post("/api/tasks", json={"title": "second"}).json()
    second_id = second["id"]
    assert client.post(f"/api/tasks/{second_id}/run", json={"prompt": "new task"}).status_code == 200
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
        json={"slug": "demo-skill", "title": "Demo Skill", "content": "# Demo Skill\n\nUse concise edits."},
    ).json()
    assert created["slug"] == "demo-skill"
    assert (skills_root / "demo-skill" / "SKILL.md").exists()

    listed = client.get("/api/skills", params={"q": "concise"}).json()["items"]
    assert [item["slug"] for item in listed] == ["demo-skill"]

    updated = client.patch("/api/skills/demo-skill", json={"content": "# Demo Skill\n\nUpdated."}).json()
    assert "Updated" in updated["content"]

    invalid = client.post("/api/skills", json={"slug": "../escape", "content": "bad"})
    assert invalid.status_code == 400

    assert client.delete("/api/skills/demo-skill").json()["deleted"] is True
    assert not (skills_root / "demo-skill" / "SKILL.md").exists()
