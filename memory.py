"""In-memory keyword search for small demonstrations."""

from __future__ import annotations


class Memory:
    def __init__(self) -> None:
        self.items: list[str] = []

    def add(self, text: str) -> None:
        if text:
            self.items.append(text)

    def search(self, query: str, limit: int = 5) -> list[str]:
        if limit <= 0:
            return []
        if not query:
            return self.items[-limit:]
        normalized = query.casefold()
        return [item for item in self.items if normalized in item.casefold()][:limit]

