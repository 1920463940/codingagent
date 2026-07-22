"""LLM environment compatibility layer.

The project now reads runtime settings through ``coding_agent.config``.  This
module keeps the older helper functions used by ``llm.py`` and existing tests.
"""

from __future__ import annotations

from typing import Optional

from coding_agent.config import load_config

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


def get_base_url() -> str:
    """Return the configured OpenAI-compatible base URL."""
    return load_config().require_base_url()


def get_api_key() -> str:
    """Return the configured API key, using CNB_TOKEN as a fallback."""
    return load_config().require_api_key()


def get_model_id() -> str:
    """Return the configured model ID."""
    return load_config().model_id


def make_client():
    """Create an OpenAI-compatible client."""
    from openai import OpenAI

    config = load_config()
    return OpenAI(
        base_url=config.require_base_url(),
        api_key=config.require_api_key(),
        timeout=config.llm_timeout,
    )


def chat(
    messages: list[dict],
    *,
    temperature: float = 0,
    tools: list[dict] | None = None,
    tool_choice: str | dict | None = None,
    stream: bool = False,
    client=None,
    model: str | None = None,
) -> "Message":
    """Call the LLM and collect the streaming response into a Message."""
    if client is None:
        client = make_client()
    if model is None:
        model = get_model_id()

    normalized_messages = [m.to_dict() if isinstance(m, Message) else m for m in messages]

    kwargs: dict = {
        "model": model,
        "messages": normalized_messages,
        "temperature": temperature,
        "stream": True,
    }
    if tools:
        kwargs["tools"] = tools
    if tool_choice is not None:
        kwargs["tool_choice"] = tool_choice

    response = client.chat.completions.create(**kwargs)
    return _collect_stream(response, print_content=stream)


def chat_stream(messages, **kwargs):
    return chat(messages, stream=True, **kwargs)


def _collect_stream(response, print_content: bool = False) -> "Message":
    """Collect all chunks from a streamed response."""
    content_parts: list[str] = []
    tool_calls_map: dict[int, dict] = {}

    for chunk in response:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta

        if delta.content:
            content_parts.append(delta.content)
            if print_content:
                print(delta.content, end="", flush=True)

        if delta.tool_calls:
            for tc_delta in delta.tool_calls:
                idx = tc_delta.index
                if idx not in tool_calls_map:
                    tool_calls_map[idx] = {"id": "", "name": "", "arguments": ""}
                if tc_delta.id:
                    tool_calls_map[idx]["id"] = tc_delta.id
                if tc_delta.function:
                    if tc_delta.function.name:
                        tool_calls_map[idx]["name"] = tc_delta.function.name
                    if tc_delta.function.arguments:
                        tool_calls_map[idx]["arguments"] += tc_delta.function.arguments

    if print_content and content_parts:
        print()

    return Message(
        content="".join(content_parts) if content_parts else None,
        tool_calls=[
            ToolCall(
                id=tool_calls_map[i]["id"],
                function=Function(
                    name=tool_calls_map[i]["name"],
                    arguments=tool_calls_map[i]["arguments"],
                ),
            )
            for i in sorted(tool_calls_map)
        ]
        if tool_calls_map
        else None,
    )


class Function:
    """tool_call.function compatibility object."""

    def __init__(self, name: str, arguments: str):
        self.name = name
        self.arguments = arguments

    def __repr__(self):
        return f"Function(name={self.name!r}, arguments={self.arguments!r})"


class ToolCall:
    """Single tool_call compatibility object."""

    def __init__(self, id: str, function: Function):
        self.id = id
        self.function = function

    def __repr__(self):
        return f"ToolCall(id={self.id!r}, function={self.function!r})"


class Message:
    """Small ChatCompletionMessage-compatible object used in tests."""

    def __init__(self, content: Optional[str], tool_calls: Optional[list] = None):
        self.content = content
        self.tool_calls = tool_calls

    def to_dict(self) -> dict:
        msg_dict: dict = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            msg_dict["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                }
                for tc in self.tool_calls
            ]
        return msg_dict

    def __repr__(self):
        if self.tool_calls:
            return f"Message(content={self.content!r}, tool_calls={self.tool_calls!r})"
        return f"Message(content={self.content!r})"
