import sys
from types import SimpleNamespace

from context import (
    ContextManager,
    SUMMARY_PREFIX,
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


def summary_messages(messages):
    return [
        message
        for message in messages
        if message.get("role") == "system"
        and str(message.get("content", "")).startswith(SUMMARY_PREFIX)
    ]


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
    manager = ContextManager(max_tokens=1000)
    result = manager.compress(messages)

    assert result == messages
    assert result is not messages
    assert manager.last_compression is None


def test_inspect_reports_context_overview():
    manager = ContextManager(max_tokens=1000)
    messages = [{"role": "system", "content": "system"}, {"role": "user", "content": "hello"}]

    overview = manager.inspect(messages)

    assert overview.message_count == 2
    assert overview.token_count == count_messages_tokens(messages, manager._encoding())
    assert overview.max_tokens == 1000
    assert overview.over_budget is False
    assert overview.has_summary is False
    assert overview.has_system is True
    assert overview.has_latest_user is True
    assert overview.token_estimator in {"tiktoken:cl100k_base", "fallback"}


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

    manager = ContextManager(max_tokens=80)
    result = manager.compress(messages)

    assert messages[0] in result
    assert messages[-1] in result
    assert len(result) < len(messages)
    assert manager.last_compression is not None
    assert manager.last_compression.before_message_count == len(messages)
    assert manager.last_compression.after_message_count == len(result)
    assert manager.last_compression.before_token_count >= manager.last_compression.after_token_count
    assert manager.last_compression.dropped_message_count > 0


def test_recent_messages_are_preferred():
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "old message: " + " word ".join(str(i) for i in range(300))},
        {
            "role": "assistant",
            "content": "old answer: " + " token ".join(str(i) for i in range(300)),
        },
        {"role": "user", "content": "recent user"},
        {"role": "assistant", "content": "recent answer"},
        {"role": "user", "content": "latest"},
    ]

    result = ContextManager(max_tokens=150).compress(messages)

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

    assert result[0] == messages[0]
    assert result[-1] == messages[-1]
    assert assistant not in result
    assert not any(message.get("role") == "tool" for message in result)
    assert summary_messages(result)


def test_incomplete_tool_call_chain_is_dropped_entirely():
    assistant = assistant_with_tools("call-1", "call-2")
    messages = [
        {"role": "system", "content": "system"},
        assistant,
        tool_result("call-1"),
        {"role": "user", "content": "latest"},
    ]

    manager = ContextManager(max_tokens=1000)
    result = manager.compress(messages)

    assert result == [messages[0], messages[-1]]
    assert manager.last_compression is not None
    assert manager.last_compression.tool_call_chain_complete is True
    assert manager.last_compression.dropped_tool_call_groups == 1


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


def test_summary_message_is_generated_when_old_history_is_trimmed():
    messages = [
        {"role": "system", "content": "system"},
        {
            "role": "user",
            "content": "Please fix API_KEY=secret-123 in workspace_bug_demo/calculator.py "
            + ("x " * 100),
        },
        {
            "role": "assistant",
            "content": "I inspected the old issue and found a bug. " + ("y " * 100),
        },
        {"role": "user", "content": "latest question"},
    ]

    manager = ContextManager(max_tokens=120)
    result = manager.compress(messages)
    summaries = summary_messages(result)

    assert result[0] == messages[0]
    assert result[-1] == messages[-1]
    assert summaries
    assert manager.inspect(result).has_summary is True
    assert manager.last_compression is not None
    assert manager.last_compression.summary_generated is True
    assert manager.last_compression.summary_retained is True
    summary = summaries[0]["content"]
    assert "Historical user goals" in summary
    assert "workspace_bug_demo/calculator.py" in summary
    assert "<redacted>" in summary
    assert "secret-123" not in summary


def test_no_summary_message_when_under_token_budget():
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "old"},
        {"role": "assistant", "content": "old answer"},
        {"role": "user", "content": "latest"},
    ]

    result = ContextManager(max_tokens=1000).compress(messages)

    assert result == messages
    assert summary_messages(result) == []


def test_summary_does_not_include_full_patch_or_sensitive_content():
    patch = "\n".join(
        f"+very long patch line {index} password=hidden-{index}" for index in range(80)
    )
    assistant = {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call-1",
                "type": "function",
                "function": {
                    "name": "apply_patch",
                    "arguments": '{"path":"src/app.py","patch":"' + patch + '"}',
                },
            }
        ],
    }
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "modify src/app.py"},
        assistant,
        tool_result("call-1", "用户已确认执行 apply_patch，exit_code: 1，pytest failed"),
        {"role": "user", "content": "latest"},
    ]

    result = ContextManager(max_tokens=90).compress(messages)
    summary = summary_messages(result)[0]["content"]

    assert "apply_patch" in summary
    assert "src/app.py" in summary
    assert "write tool confirmed by user" in summary
    assert "tests failed or need more fixes" in summary
    assert "hidden-1" not in summary
    assert "very long patch line 79" not in summary


def test_summary_counts_against_token_budget_and_can_be_dropped():
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "old " + ("x" * 400)},
        {"role": "assistant", "content": "old answer " + ("y" * 400)},
        {"role": "user", "content": "latest " + ("z" * 400)},
    ]

    result = ContextManager(max_tokens=1).compress(messages)

    assert result == [messages[0], messages[-1]]
    assert summary_messages(result) == []


def test_summary_keeps_recent_complete_tool_chain_intact():
    old_assistant = assistant_with_tools("old-call", arguments='{"path":"old.py"}')
    recent_assistant = assistant_with_tools("recent-call", arguments='{"path":"recent.py"}')
    recent_result = tool_result("recent-call", "read recent.py")
    messages = [
        {"role": "system", "content": "system"},
        {"role": "user", "content": "old task " + ("x" * 200)},
        old_assistant,
        tool_result("old-call", "read old.py"),
        {"role": "user", "content": "recent task"},
        recent_assistant,
        recent_result,
        {"role": "user", "content": "latest"},
    ]

    manager = ContextManager(max_tokens=90)
    result = manager.compress(messages)

    assert summary_messages(result)
    assert recent_assistant in result
    assert recent_result in result
    assert manager.last_compression is not None
    assert manager.last_compression.tool_call_chain_complete is True
