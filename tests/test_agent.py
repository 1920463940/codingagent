import copy
from types import SimpleNamespace

from agent import Agent


def tool_call(call_id, name, arguments):
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


class FakeLLM:
    def __init__(self, messages):
        self.responses = iter(messages)
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        return next(self.responses)


class FakeTools:
    def __init__(self):
        self.calls = []

    def to_schemas(self):
        return [{"type": "function"}]

    def invoke(self, name, args):
        self.calls.append((name, args))
        return "ok"


def test_agent_executes_tool_then_returns_answer():
    llm = FakeLLM(
        [
            SimpleNamespace(
                content=None, tool_calls=[tool_call("1", "read_file", '{"path":"a.py"}')]
            ),
            SimpleNamespace(content="完成", tool_calls=[]),
        ]
    )
    tools = FakeTools()
    agent = Agent(llm, tools, "system")

    assert agent.run("fix") == "完成"
    assert tools.calls == [("read_file", {"path": "a.py"})]
    second_messages = llm.calls[1]["messages"]
    assert second_messages[-1] == {"role": "tool", "tool_call_id": "1", "content": "ok"}


def test_agent_reports_bad_json_to_model():
    llm = FakeLLM(
        [
            SimpleNamespace(content=None, tool_calls=[tool_call("1", "read_file", "{bad")]),
            SimpleNamespace(content="参数有误", tool_calls=None),
        ]
    )
    tools = FakeTools()
    result = Agent(llm, tools, "system").run("fix")
    assert result == "参数有误"
    assert tools.calls == []
    assert "工具参数无效" in llm.calls[1]["messages"][-1]["content"]


def test_agent_iteration_limit():
    repeating = [
        SimpleNamespace(content=None, tool_calls=[tool_call(str(i), "x", "{}")]) for i in range(2)
    ]
    assert (
        Agent(FakeLLM(repeating), FakeTools(), "system")
        .run("fix", max_iterations=2)
        .startswith("达到最大迭代次数")
    )
