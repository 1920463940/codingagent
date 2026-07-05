"""Course-compatible LLM wrapper backed by the shared _env module."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import _env


class LLMClient:
    def __init__(
        self,
        model: str | None = None,
        client: Any | None = None,
    ) -> None:
        self.client = client if client is not None else _env.make_client()
        self.model = model if model is not None else _env.get_model_id()

    def chat(self, messages: list[Any], tools: list[dict[str, Any]] | None = None) -> Any:
        return _env.chat(
            messages,
            tools=tools,
            client=self.client,
            model=self.model,
        )

    def chat_stream(
        self, messages: list[Any], tools: list[dict[str, Any]] | None = None
    ) -> Any:
        return _env.chat_stream(
            messages,
            tools=tools,
            client=self.client,
            model=self.model,
        )

    def count_tokens(self, messages: Iterable[Any]) -> int:
        length = 0
        for message in messages:
            content = message.get("content", "") if isinstance(message, dict) else str(message)
            length += len(str(content))
        return max(1, length // 4)
