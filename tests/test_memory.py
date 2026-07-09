import json

import pytest

from memory import LongTermMemory, Memory, MemoryStoreError


def test_add_and_search():
    memory = Memory()
    memory.add("")
    memory.add("Fixed Calculator")
    memory.add("Added tests")
    memory.add("calculator docs")
    assert memory.search("CALCULATOR") == ["Fixed Calculator", "calculator docs"]
    assert memory.search("", limit=2) == ["Added tests", "calculator docs"]
    assert memory.search("", limit=0) == []


def test_long_term_memory_creates_missing_file(tmp_path):
    path = tmp_path / "memories.json"

    memory = LongTermMemory(path=path)

    assert path.exists()
    assert memory.list_memories() == []
    assert json.loads(path.read_text(encoding="utf-8")) == []


def test_long_term_memory_add_list_search_delete_and_clear(tmp_path):
    memory = LongTermMemory(path=tmp_path / "memories.json")

    first = memory.add_memory("Keep Calculator Plan", tags=["demo"])
    second = memory.add_memory("Other note")

    assert first["id"].startswith("mem_")
    assert first["text"] == "Keep Calculator Plan"
    assert first["tags"] == ["demo"]
    assert [item["id"] for item in memory.list_memories()] == [first["id"], second["id"]]
    assert [item["id"] for item in memory.search_memory("calculator")] == [first["id"]]
    assert [item["id"] for item in memory.search_memory("DEMO")] == [first["id"]]

    assert memory.delete_memory(first["id"]) is True
    assert memory.delete_memory("missing") is False
    assert [item["id"] for item in memory.list_memories()] == [second["id"]]
    assert memory.clear_memories() == 1
    assert memory.list_memories() == []


def test_long_term_memory_redacts_sensitive_content(tmp_path):
    memory = LongTermMemory(path=tmp_path / "memories.json")

    record = memory.add_memory(
        "OPENAI_API_KEY=sk-secret token: abc CNB_TOKEN='cnb-secret' password=hunter2"
    )

    assert "sk-secret" not in record["text"]
    assert "abc" not in record["text"]
    assert "cnb-secret" not in record["text"]
    assert "hunter2" not in record["text"]
    assert record["text"].count("<redacted>") >= 4


def test_long_term_memory_truncates_long_content(tmp_path):
    memory = LongTermMemory(path=tmp_path / "memories.json", max_text_chars=10)

    record = memory.add_memory("x" * 30)

    assert record["text"] == "x" * 10 + "...[已截断]"


def test_long_term_memory_corrupt_json_raises_clear_error(tmp_path):
    path = tmp_path / "memories.json"
    path.write_text("{not json", encoding="utf-8")

    with pytest.raises(MemoryStoreError, match="JSON 文件损坏"):
        LongTermMemory(path=path)

    assert path.read_text(encoding="utf-8") == "{not json"


def test_long_term_memory_rejects_non_list_json(tmp_path):
    path = tmp_path / "memories.json"
    path.write_text("{}", encoding="utf-8")

    with pytest.raises(MemoryStoreError, match="应为列表"):
        LongTermMemory(path=path)
