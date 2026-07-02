from context import ContextManager


def test_returns_copy_when_under_limit():
    messages = [{"role": "system"}, {"role": "user"}]
    result = ContextManager(3).compress(messages)
    assert result == messages
    assert result is not messages


def test_keeps_system_and_recent_messages():
    messages = [{"role": "system", "content": "s"}] + [
        {"role": "user", "content": str(i)} for i in range(5)
    ]
    assert ContextManager(3).compress(messages) == [messages[0], messages[-2], messages[-1]]

