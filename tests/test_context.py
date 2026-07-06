from types import SimpleNamespace

from context import ContextManager


def tool_call(call_id):
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": "read_file", "arguments": "{}"},
    }


def assistant_with_tools(*call_ids):
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [tool_call(call_id) for call_id in call_ids],
    }


def tool_result(call_id):
    return {"role": "tool", "tool_call_id": call_id, "content": "ok"}


def test_returns_copy_when_under_limit():
    messages = [{"role": "system"}, {"role": "user"}]
    result = ContextManager(3).compress(messages)
    assert result == messages
    assert result is not messages


def test_system_and_latest_user_are_always_kept():
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "old"},
        {"role": "assistant", "content": "old answer"},
        {"role": "user", "content": "latest"},
    ]

    result = ContextManager(2).compress(messages)

    assert result == [messages[0], messages[-1]]
    assert result[0]["role"] == "system"


def test_old_messages_are_removed_over_limit():
    messages = [{"role": "system", "content": "s"}] + [
        {"role": "user", "content": str(index)} for index in range(5)
    ]

    assert ContextManager(3).compress(messages) == [
        messages[0],
        messages[-2],
        messages[-1],
    ]


def test_regular_user_assistant_history_uses_sliding_window():
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "u1"},
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "u2"},
        {"role": "assistant", "content": "a2"},
        {"role": "user", "content": "u3"},
    ]

    result = ContextManager(4).compress(messages)

    assert result == [messages[0], messages[3], messages[4], messages[5]]


def test_complete_tool_call_chain_is_kept_as_one_group():
    assistant = assistant_with_tools("call-1", "call-2")
    first_result = tool_result("call-1")
    second_result = tool_result("call-2")
    latest_user = {"role": "user", "content": "continue"}
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "old"},
        {"role": "assistant", "content": "old answer"},
        assistant,
        first_result,
        second_result,
        latest_user,
    ]

    result = ContextManager(5).compress(messages)

    assert result == [
        messages[0],
        assistant,
        first_result,
        second_result,
        latest_user,
    ]


def test_object_assistant_tool_call_chain_is_supported():
    assistant = SimpleNamespace(
        content=None,
        tool_calls=[SimpleNamespace(id="call-1")],
    )
    result_message = tool_result("call-1")
    latest_user = {"role": "user", "content": "continue"}
    messages = [
        {"role": "system", "content": "system"},
        assistant,
        result_message,
        latest_user,
    ]

    result = ContextManager(4).compress(messages)

    assert result == messages


def test_tool_call_chain_is_dropped_when_it_cannot_fit():
    assistant = assistant_with_tools("call-1", "call-2")
    messages = [
        {"role": "system", "content": "system"},
        assistant,
        tool_result("call-1"),
        tool_result("call-2"),
        {"role": "user", "content": "latest"},
    ]

    result = ContextManager(3).compress(messages)

    assert result == [messages[0], messages[-1]]


def test_incomplete_tool_call_chain_is_dropped_entirely():
    assistant = assistant_with_tools("call-1", "call-2")
    messages = [
        {"role": "system", "content": "system"},
        assistant,
        tool_result("call-1"),
        {"role": "user", "content": "latest"},
    ]

    result = ContextManager(10).compress(messages)

    assert result == [messages[0], messages[-1]]
