import copy
from types import SimpleNamespace

import pytest

from agent import Agent
from session import AgentSession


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


@pytest.mark.parametrize(
    ("tool_name", "arguments"),
    [
        ("list_dir", '{"path":"."}'),
        ("read_file", '{"path":"a.py"}'),
        ("bash", '{"command":"python -m pytest tests -q"}'),
        ("git_status", "{}"),
        ("git_diff", "{}"),
    ],
)
def test_read_only_tool_does_not_request_approval(tool_name, arguments):
    approvals = []
    tools = FakeTools()
    llm = FakeLLM(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[tool_call("1", tool_name, arguments)],
            ),
            answer("done"),
        ]
    )
    agent = Agent(
        llm,
        tools,
        "system",
        approval_callback=lambda name, args: approvals.append((name, args)) or True,
    )

    assert agent.run("read") == "done"
    assert approvals == []
    assert tools.calls[0][0] == tool_name


@pytest.mark.parametrize(
    ("tool_name", "arguments"),
    [
        (
            "edit_file",
            '{"path":"a.py","old":"x","new":"y"}',
        ),
        (
            "write_file",
            '{"path":"a.py","content":"print(1)"}',
        ),
        (
            "apply_patch",
            '{"path":"a.py","patch":"@@\\n-x\\n+y\\n"}',
        ),
    ],
)
def test_write_tools_request_approval_before_execution(tool_name, arguments):
    events = []
    tools = FakeTools(events)
    llm = FakeLLM(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[tool_call("1", tool_name, arguments)],
            ),
            answer("done"),
        ]
    )

    def approve(name, args):
        events.append(("approval", name))
        return True

    Agent(llm, tools, "system", approval_callback=approve).run("edit")

    assert events == [("approval", tool_name), ("invoke", tool_name)]


def test_yes_executes_write_and_records_confirmation_in_session():
    tools = FakeTools()
    llm = FakeLLM(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "write_file",
                        '{"path":"a.py","content":"print(1)"}',
                    )
                ],
            ),
            answer("saved"),
        ]
    )
    session = AgentSession(
        Agent(llm, tools, "system", approval_callback=lambda name, args: True)
    )

    assert session.ask("write it") == "saved"
    assert tools.calls == [
        ("write_file", {"path": "a.py", "content": "print(1)"})
    ]
    tool_message = next(
        message
        for message in session.messages
        if isinstance(message, dict) and message.get("role") == "tool"
    )
    assert "用户已确认执行 write_file" in tool_message["content"]


def test_no_cancels_write_and_records_rejection_in_session():
    tools = FakeTools()
    llm = FakeLLM(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "edit_file",
                        '{"path":"a.py","old":"x","new":"y"}',
                    )
                ],
            ),
        ]
    )
    session = AgentSession(
        Agent(llm, tools, "system", approval_callback=lambda name, args: False)
    )

    result = session.ask("edit it")

    assert result == "已取消修改：edit_file 未获用户批准，未执行写入。"
    assert tools.calls == []
    tool_message = next(
        message
        for message in session.messages
        if isinstance(message, dict) and message.get("role") == "tool"
    )
    assert "用户拒绝执行 edit_file" in tool_message["content"]
    assert "工具未执行" in tool_message["content"]
    assert session.change_tracker.has_changes is False


def test_missing_callback_does_not_silently_allow_write():
    tools = FakeTools()
    llm = FakeLLM(
        [
            SimpleNamespace(
                content=None,
                tool_calls=[
                    tool_call(
                        "1",
                        "write_file",
                        '{"path":"a.py","content":"legacy"}',
                    )
                ],
            ),
        ]
    )

    result = Agent(llm, tools, "system").run("legacy write")

    assert result == "已取消修改：write_file 未获用户批准，未执行写入。"
    assert tools.calls == []
