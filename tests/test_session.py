import copy
from types import SimpleNamespace

from agent import Agent
from session import AgentSession


class FakeLLM:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        return next(self.responses)


class FakeTools:
    def to_schemas(self):
        return []

    def invoke(self, name, args):
        return "unused"


def answer(content):
    return SimpleNamespace(content=content, tool_calls=[])


def test_first_ask_saves_user_and_assistant():
    session = AgentSession(Agent(FakeLLM([answer("第一轮回答")]), FakeTools(), "system"))

    assert session.ask("第一轮问题") == "第一轮回答"
    assert session.messages == [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "第一轮问题"},
        {"role": "assistant", "content": "第一轮回答"},
    ]


def test_second_ask_keeps_first_turn_context():
    llm = FakeLLM([answer("第一轮回答"), answer("第二轮回答")])
    session = AgentSession(Agent(llm, FakeTools(), "system"))

    session.ask("第一轮问题")
    session.ask("继续刚才的问题")

    second_call_messages = llm.calls[1]["messages"]
    assert second_call_messages == [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "第一轮问题"},
        {"role": "assistant", "content": "第一轮回答"},
        {"role": "user", "content": "继续刚才的问题"},
    ]
    assert session.messages[-1] == {"role": "assistant", "content": "第二轮回答"}


def test_clear_keeps_only_system_prompt():
    session = AgentSession(Agent(FakeLLM([answer("回答")]), FakeTools(), "system"))
    session.ask("问题")

    session.clear()

    assert session.messages == [{"role": "system", "content": "system"}]


def test_agent_run_old_interface_still_works():
    llm = FakeLLM([answer("旧接口回答")])
    agent = Agent(llm, FakeTools(), "system")

    assert agent.run("旧接口问题") == "旧接口回答"
    assert llm.calls[0]["messages"] == [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "旧接口问题"},
    ]
