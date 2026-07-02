from types import SimpleNamespace

import pytest

from llm import LLMClient


class FakeCompletions:
    def __init__(self):
        self.kwargs = []

    def create(self, **kwargs):
        self.kwargs.append(kwargs)
        if kwargs.get("stream"):
            return iter(
                [
                    SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="你"))]),
                    SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=None))]),
                    SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="好"))]),
                ]
            )
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))])


def fake_client():
    completions = FakeCompletions()
    return SimpleNamespace(chat=SimpleNamespace(completions=completions)), completions


def test_chat_and_stream():
    client, completions = fake_client()
    llm = LLMClient(model="test-model", client=client)
    assert llm.chat([{"role": "user", "content": "hi"}]).content == "ok"
    assert "".join(llm.chat_stream([{"role": "user", "content": "hi"}])) == "你好"
    assert completions.kwargs[0]["model"] == "test-model"
    assert "tools" not in completions.kwargs[0]


def test_missing_key_is_clear(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    llm = LLMClient(client=None)
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        llm.chat([])


def test_count_tokens_has_minimum():
    llm = LLMClient(client=object())
    assert llm.count_tokens([]) == 1
    assert llm.count_tokens([{"content": "12345678"}]) == 2

