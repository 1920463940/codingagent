import sys
from types import SimpleNamespace

from context import (
    ContextManager,
    count_message_tokens,
    count_messages_tokens,
    should_compress,
)


def tool_call(call_id, arguments="{}"):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": "read_file", "arguments": arguments},
    }


def assistant_with_tools(*call_ids, arguments="{}"):
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [tool_call(call_id, arguments=arguments) for call_id in call_ids],
    }


def tool_result(call_id, content="ok"):
    return {"role": "tool", "tool_call_id": call_id, "content": content}


def test_token_count_covers_role_content_tool_calls_and_tool_ids():
    message = {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call-1",
                "type": "function",
                "function": {"name": "read_file", "arguments": '{"path":"a.py"}'},
            }
        ],
    }
    tool_message = {"role": "tool", "tool_call_id": "call-1", "content": "result"}

    assert count_message_tokens(message) > count_message_tokens(
        {"role": "assistant", "content": None}
    )
    assert count_message_tokens(tool_message) > count_message_tokens(
        {"role": "tool", "content": "result"}
    )


def test_should_compress_uses_token_budget():
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "x" * 200}]

    assert should_compress(messages, max_tokens=1) is True
    assert should_compress(messages, max_tokens=count_messages_tokens(messages) + 100) is False


def test_returns_copy_when_under_token_budget():
    messages = [{"role": "system"}, {"role": "user", "content": "hello"}]
    result = ContextManager(max_tokens=1000).compress(messages)
    assert result == messages
    assert result is not messages


def test_system_and_latest_user_are_always_kept():
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "old" * 100},
        {"role": "assistant", "content": "old answer" * 100},
        {"role": "user", "content": "latest"},
    ]

    result = ContextManager(max_tokens=20).compress(messages)

    assert result[0] == messages[0]
    assert result[-1] == messages[-1]
    assert messages[1] not in result


def test_old_messages_are_removed_over_token_budget():
    messages = [{"role": "system", "content": "s"}] + [
        {"role": "user", "content": "message " + str(index) + " " + ("x" * 80)}
        for index in range(5)
    ]

    result = ContextManager(max_tokens=80).compress(messages)

    assert messages[0] in result
    assert messages[-1] in result
    assert len(result) < len(messages)


def test_recent_messages_are_preferred():
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "old " + ("x" * 80)},
        {"role": "assistant", "content": "old answer " + ("x" * 80)},
        {"role": "user", "content": "recent user"},
        {"role": "assistant", "content": "recent answer"},
        {"role": "user", "content": "latest"},
    ]

    result = ContextManager(max_tokens=80).compress(messages)

    assert messages[-1] in result
    assert messages[-2] in result
    assert messages[1] not in result


def test_complete_tool_call_chain_is_kept_as_one_group():
    assistant = assistant_with_tools("call-1", "call-2")
    first_result = tool_result("call-1")
    second_result = tool_result("call-2")
    latest_user = {"role": "user", "content": "continue"}
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "old " + ("x" * 200)},
        assistant,
        first_result,
        second_result,
        latest_user,
    ]

    result = ContextManager(max_tokens=120).compress(messages)

    assert assistant in result
    assert first_result in result
    assert second_result in result
    assert latest_user in result


def test_tool_call_chain_is_dropped_when_it_cannot_fit():
    assistant = assistant_with_tools("call-1", "call-2", arguments='{"path":"' + ("x" * 800) + '"}')
    messages = [
        {"role": "system", "content": "system"},
        assistant,
        tool_result("call-1", "x" * 800),
        tool_result("call-2", "x" * 800),
        {"role": "user", "content": "latest"},
    ]

    result = ContextManager(max_tokens=60).compress(messages)

    assert result == [messages[0], messages[-1]]


def test_incomplete_tool_call_chain_is_dropped_entirely():
    assistant = assistant_with_tools("call-1", "call-2")
    messages = [
        {"role": "system", "content": "system"},
        assistant,
        tool_result("call-1"),
        {"role": "user", "content": "latest"},
    ]

    result = ContextManager(max_tokens=1000).compress(messages)

    assert result == [messages[0], messages[-1]]


def test_mismatched_tool_call_id_is_dropped_entirely():
    assistant = assistant_with_tools("call-1")
    messages = [
        {"role": "system", "content": "system"},
        assistant,
        tool_result("other-call"),
        {"role": "user", "content": "latest"},
    ]

    result = ContextManager(max_tokens=1000).compress(messages)

    assert result == [messages[0], messages[-1]]


def test_orphan_tool_result_is_dropped():
    messages = [
        {"role": "system", "content": "system"},
        tool_result("call-1"),
        {"role": "user", "content": "latest"},
    ]

    result = ContextManager(max_tokens=1000).compress(messages)

    assert result == [messages[0], messages[-1]]


def test_object_assistant_tool_call_chain_is_supported():
    assistant = SimpleNamespace(
        content=None,
        tool_calls=[
            SimpleNamespace(
                id="call-1",
                type="function",
                function=SimpleNamespace(name="read_file", arguments="{}"),
            )
        ],
    )
    result_message = tool_result("call-1")
    latest_user = {"role": "user", "content": "continue"}
    messages = [
        {"role": "system", "content": "system"},
        assistant,
        result_message,
        latest_user,
    ]

    result = ContextManager(max_tokens=1000).compress(messages)

    assert result == messages


def test_single_long_latest_user_does_not_return_empty_list():
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "x" * 10000},
    ]

    result = ContextManager(max_tokens=1).compress(messages)

    assert result == messages


def test_fallback_without_tiktoken_still_counts(monkeypatch):
    monkeypatch.setitem(sys.modules, "tiktoken", None)
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "x" * 200}]

    assert should_compress(messages, max_tokens=1) is True
    assert ContextManager(max_tokens=30).compress(messages)[-1] == messages[-1]
