import copy
from types import SimpleNamespace

from agent import Agent
from context import ContextManager
from memory import LongTermMemory, VectorMemory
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


def test_session_applies_context_manager_before_agent_call():
    llm = FakeLLM([answer("新回答")])
    session = AgentSession(
        Agent(llm, FakeTools(), "system"),
        context_manager=ContextManager(max_tokens=20),
    )
    session.messages[:] = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "u1 " + ("x" * 1000)},
        {"role": "assistant", "content": "a1 " + ("x" * 1000)},
        {"role": "user", "content": "u2"},
        {"role": "assistant", "content": "a2"},
    ]

    session.ask("u3")

    sent_messages = llm.calls[0]["messages"]
    assert sent_messages[0] == {"role": "system", "content": "system"}
    assert sent_messages[-1] == {"role": "user", "content": "u3"}
    assert {"role": "user", "content": "u1 " + ("x" * 1000)} not in sent_messages


def test_session_without_context_manager_keeps_original_behavior():
    llm = FakeLLM([answer("回答")])
    session = AgentSession(Agent(llm, FakeTools(), "system"))
    session.messages.extend(
        [
            {"role": "user", "content": "old"},
            {"role": "assistant", "content": "old answer"},
        ]
    )

    session.ask("latest")

    assert llm.calls[0]["messages"] == [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "old"},
        {"role": "assistant", "content": "old answer"},
        {"role": "user", "content": "latest"},
    ]


def test_session_ask_records_recent_trace():
    session = AgentSession(Agent(FakeLLM([answer("trace answer")]), FakeTools(), "system"))

    session.ask("trace question")

    assert "trace question" in session.describe_trace()
    assert "trace answer" in session.describe_trace()
    assert "# 任务报告" in session.generate_report()


def test_empty_trace_has_clear_message():
    session = AgentSession(Agent(FakeLLM([answer("unused")]), FakeTools(), "system"))

    assert session.describe_trace() == "当前会话还没有可显示的运行轨迹。"
    assert session.generate_report() == "当前会话还没有可生成报告的任务轨迹。"


def test_session_describe_context_returns_overview():
    session = AgentSession(
        Agent(FakeLLM([answer("unused")]), FakeTools(), "system"),
        context_manager=ContextManager(max_tokens=1000),
    )
    session.messages.append({"role": "user", "content": "hello"})

    overview = session.describe_context()

    assert "当前上下文概览" in overview
    assert "messages 数量: 2" in overview
    assert "max token budget: 1000" in overview
    assert "是否超过预算: 否" in overview


def test_session_describe_context_detail_after_compression():
    llm = FakeLLM([answer("回答")])
    session = AgentSession(
        Agent(llm, FakeTools(), "system"),
        context_manager=ContextManager(max_tokens=20),
    )
    session.messages.extend(
        [
            {"role": "user", "content": "old " + ("x" * 1000)},
            {"role": "assistant", "content": "old answer " + ("x" * 1000)},
        ]
    )

    session.ask("latest")
    detail = session.describe_context_detail()

    assert "最近一次上下文裁剪详情" in detail
    assert "裁剪前消息数" in detail
    assert "裁剪后消息数" in detail
    assert "被裁掉消息数" in detail


def test_session_context_detail_is_clear_without_compression():
    session = AgentSession(
        Agent(FakeLLM([answer("unused")]), FakeTools(), "system"),
        context_manager=ContextManager(max_tokens=1000),
    )

    assert session.describe_context_detail() == "当前会话尚未发生上下文裁剪。"


def test_clear_resets_context_observation():
    llm = FakeLLM([answer("回答")])
    session = AgentSession(
        Agent(llm, FakeTools(), "system"),
        context_manager=ContextManager(max_tokens=20),
    )
    session.messages.extend(
        [
            {"role": "user", "content": "old " + ("x" * 1000)},
            {"role": "assistant", "content": "old answer " + ("x" * 1000)},
        ]
    )
    session.ask("latest")

    session.clear()

    assert session.describe_context_detail() == "当前会话尚未发生上下文裁剪。"
    assert "messages 数量: 1" in session.describe_context()


def test_session_without_context_manager_context_methods_do_not_fail():
    session = AgentSession(Agent(FakeLLM([answer("unused")]), FakeTools(), "system"))

    assert session.describe_context() == "当前会话未启用 ContextManager。"
    assert session.describe_context_detail() == "当前会话未启用 ContextManager。"


def test_clear_removes_recent_trace():
    session = AgentSession(Agent(FakeLLM([answer("trace answer")]), FakeTools(), "system"))
    session.ask("trace question")

    session.clear()

    assert session.describe_trace() == "当前会话还没有可显示的运行轨迹。"


def test_trace_survives_token_budget_context_compression():
    llm = FakeLLM([answer("trace answer")])
    session = AgentSession(
        Agent(llm, FakeTools(), "system"),
        context_manager=ContextManager(max_tokens=20),
    )
    session.messages.extend(
        [
            {"role": "user", "content": "old " + ("x" * 1000)},
            {"role": "assistant", "content": "old answer " + ("x" * 1000)},
        ]
    )

    session.ask("latest trace question")

    assert "latest trace question" in session.describe_trace()
    assert "trace answer" in session.generate_report()
    assert llm.calls[0]["messages"][0] == {"role": "system", "content": "system"}
    assert llm.calls[0]["messages"][-1] == {
        "role": "user",
        "content": "latest trace question",
    }


def test_session_long_term_memory_methods_are_manual_and_off_prompt(tmp_path):
    llm = FakeLLM([answer("answer")])
    long_term_memory = LongTermMemory(path=tmp_path / "memories.json")
    session = AgentSession(
        Agent(llm, FakeTools(), "system"),
        long_term_memory=long_term_memory,
    )

    saved = session.remember("Keep Original Case token=secret")

    assert "已保存长期记忆: mem_" in saved
    assert "Keep Original Case" in session.describe_memories()
    assert "secret" not in session.describe_memories()
    assert "<redacted>" in session.describe_memories()
    assert "Keep Original Case" in session.search_memories("original")
    assert session.messages == [{"role": "system", "content": "system"}]

    session.ask("question")

    assert all("Keep Original Case" not in str(message) for message in llm.calls[0]["messages"])


def test_session_clear_does_not_clear_long_term_memory(tmp_path):
    long_term_memory = LongTermMemory(path=tmp_path / "memories.json")
    session = AgentSession(
        Agent(FakeLLM([answer("answer")]), FakeTools(), "system"),
        long_term_memory=long_term_memory,
    )
    session.remember("Persistent note")

    session.clear()

    assert session.messages == [{"role": "system", "content": "system"}]
    assert "Persistent note" in session.describe_memories()


def test_session_forget_memory_and_forget_all(tmp_path):
    long_term_memory = LongTermMemory(path=tmp_path / "memories.json")
    session = AgentSession(
        Agent(FakeLLM([answer("unused")]), FakeTools(), "system"),
        long_term_memory=long_term_memory,
    )
    first = long_term_memory.add_memory("first")
    long_term_memory.add_memory("second")

    assert session.forget_memory(first["id"]) == f"已删除长期记忆: {first['id']}"
    assert session.forget_memory("missing") == "未找到长期记忆: missing"
    assert session.forget_all_memories() == "已清空 1 条长期记忆。"
    assert session.describe_memories() == "暂无长期记忆。"


def test_session_semantic_search_memories_is_manual_and_off_prompt(tmp_path):
    llm = FakeLLM([answer("answer")])
    vector_memory = VectorMemory(path=tmp_path / "memories.json")
    session = AgentSession(
        Agent(llm, FakeTools(), "system"),
        long_term_memory=vector_memory,
    )
    vector_memory.add_memory("修复 demo_workspace/calculator.py 的 add 函数错误")

    result = session.semantic_search_memories("加法函数问题")

    assert "add 函数错误" in result
    assert "similarity=" in result
    assert session.messages == [{"role": "system", "content": "system"}]

    session.ask("question")

    assert all("add 函数错误" not in str(message) for message in llm.calls[0]["messages"])


def test_session_clear_does_not_clear_vector_memory(tmp_path):
    vector_memory = VectorMemory(path=tmp_path / "memories.json")
    session = AgentSession(
        Agent(FakeLLM([answer("unused")]), FakeTools(), "system"),
        long_term_memory=vector_memory,
    )
    vector_memory.add_memory("修复 add 函数错误")

    session.clear()

    assert "add 函数错误" in session.semantic_search_memories("加法函数问题")
