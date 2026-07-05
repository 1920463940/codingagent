from types import SimpleNamespace

import llm
from llm import LLMClient


def test_initialization_uses_course_env_helpers(monkeypatch):
    client = object()
    monkeypatch.setattr(llm._env, "make_client", lambda: client)
    monkeypatch.setattr(llm._env, "get_model_id", lambda: "course-model")

    wrapper = LLMClient()

    assert wrapper.client is client
    assert wrapper.model == "course-model"


def test_explicit_client_and_model_skip_env_helpers(monkeypatch):
    def unexpected():
        raise AssertionError("不应调用环境 helper")

    monkeypatch.setattr(llm._env, "make_client", unexpected)
    monkeypatch.setattr(llm._env, "get_model_id", unexpected)
    client = object()

    wrapper = LLMClient(client=client, model="test-model")

    assert wrapper.client is client
    assert wrapper.model == "test-model"


def test_chat_delegates_to_course_env(monkeypatch):
    calls = []
    expected = SimpleNamespace(content="ok", tool_calls=None)

    def fake_chat(messages, **kwargs):
        calls.append((messages, kwargs))
        return expected

    monkeypatch.setattr(llm._env, "chat", fake_chat)
    client = object()
    wrapper = LLMClient(client=client, model="test-model")
    messages = [{"role": "user", "content": "hi"}]
    tools = [{"type": "function"}]

    assert wrapper.chat(messages, tools=tools) is expected
    assert calls == [
        (
            messages,
            {"tools": tools, "client": client, "model": "test-model"},
        )
    ]


def test_chat_stream_uses_course_native_message_contract(monkeypatch):
    expected = SimpleNamespace(content="你好", tool_calls=None)
    calls = []

    def fake_chat_stream(messages, **kwargs):
        calls.append((messages, kwargs))
        return expected

    monkeypatch.setattr(llm._env, "chat_stream", fake_chat_stream)
    client = object()
    wrapper = LLMClient(client=client, model="test-model")
    messages = [{"role": "user", "content": "hi"}]

    assert wrapper.chat_stream(messages) is expected
    assert calls == [
        (
            messages,
            {"tools": None, "client": client, "model": "test-model"},
        )
    ]


def test_count_tokens_has_minimum():
    wrapper = LLMClient(client=object(), model="test-model")
    assert wrapper.count_tokens([]) == 1
    assert wrapper.count_tokens([{"content": "12345678"}]) == 2

