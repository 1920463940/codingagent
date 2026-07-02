"""A small wrapper around the OpenAI Chat Completions API."""

from __future__ import annotations

import os
from collections.abc import Iterable, Iterator
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI


class LLMClient:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        client: Any | None = None,
    ) -> None:
        load_dotenv()
        self.api_key = api_key or os.getenv("OPENAI_API_KEY")
        self.base_url = base_url or os.getenv("OPENAI_BASE_URL")
        self.model = model or os.getenv("OPENAI_MODEL") or "gpt-4o-mini"
        self.client = client

        if self.client is None and self.api_key:
            kwargs: dict[str, Any] = {"api_key": self.api_key}
            if self.base_url:
                kwargs["base_url"] = self.base_url
            self.client = OpenAI(**kwargs)

    def _require_client(self) -> Any:
        if self.client is None:
            raise RuntimeError("未配置 OPENAI_API_KEY，请复制 .env.example 为 .env 并填写密钥")
        return self.client

    def chat(self, messages: list[Any], tools: list[dict[str, Any]] | None = None) -> Any:
        kwargs: dict[str, Any] = {"model": self.model, "messages": messages}
        if tools:
            kwargs["tools"] = tools
        response = self._require_client().chat.completions.create(**kwargs)
        return response.choices[0].message

    def chat_stream(
        self, messages: list[Any], tools: list[dict[str, Any]] | None = None
    ) -> Iterator[str]:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": True,
        }
        if tools:
            kwargs["tools"] = tools
        stream = self._require_client().chat.completions.create(**kwargs)
        for chunk in stream:
            text = chunk.choices[0].delta.content
            if text:
                yield text

    def count_tokens(self, messages: Iterable[Any]) -> int:
        length = 0
        for message in messages:
            content = message.get("content", "") if isinstance(message, dict) else str(message)
            length += len(str(content))
        return max(1, length // 4)

