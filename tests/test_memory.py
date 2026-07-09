import json

import pytest

from memory import (
    HashEmbeddingProvider,
    LongTermMemory,
    Memory,
    MemoryStoreError,
    VectorMemory,
    cosine_similarity,
)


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


def test_cosine_similarity_normal_empty_zero_and_mismatch():
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert cosine_similarity([], [1.0]) == 0.0
    assert cosine_similarity([0.0, 0.0], [1.0, 2.0]) == 0.0
    with pytest.raises(ValueError, match="长度不一致"):
        cosine_similarity([1.0], [1.0, 2.0])


def test_hash_embedding_provider_is_stable_and_offline():
    provider = HashEmbeddingProvider(dimension=16)

    first = provider.embed("add 函数错误")
    second = provider.embed("add 函数错误")

    assert first == second
    assert len(first) == 16
    assert any(value != 0 for value in first)


def test_vector_memory_adds_embedding_metadata(tmp_path):
    memory = VectorMemory(path=tmp_path / "memories.json")

    record = memory.add_memory("修复 demo_workspace/calculator.py 的 add 函数错误")

    assert record["embedding_model"] == "hash-v1"
    assert isinstance(record["embedding"], list)
    assert len(record["embedding"]) == 64
    stored = memory.list_memories()[0]
    assert stored["embedding"] == record["embedding"]


def test_vector_memory_semantic_search_finds_related_memory(tmp_path):
    memory = VectorMemory(path=tmp_path / "memories.json")
    related = memory.add_memory("修复 demo_workspace/calculator.py 的 add 函数错误")
    memory.add_memory("更新 README 中的 CI 说明")

    results = memory.semantic_search("加法函数问题")

    assert results[0]["id"] == related["id"]
    assert results[0]["similarity"] > 0
    assert "add 函数错误" in results[0]["text"]


def test_vector_memory_semantic_top_k_and_sorting(tmp_path):
    memory = VectorMemory(path=tmp_path / "memories.json")
    memory.add_memory("修复 add 加法函数 bug")
    memory.add_memory("添加 pytest 测试")
    memory.add_memory("整理 README 文档")

    results = memory.semantic_search("加法函数问题", top_k=2)

    assert len(results) == 2
    assert results[0]["similarity"] >= results[1]["similarity"]
    assert memory.semantic_search("加法函数问题", top_k=0) == []


def test_vector_memory_supports_legacy_records_without_embedding(tmp_path):
    path = tmp_path / "memories.json"
    path.write_text(
        json.dumps(
            [
                {
                    "id": "mem_old",
                    "text": "修复 add 函数错误",
                    "tags": [],
                    "created_at": "2026-01-01T00:00:00+00:00",
                    "updated_at": "2026-01-01T00:00:00+00:00",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    memory = VectorMemory(path=path)

    results = memory.semantic_search("加法函数问题")

    assert results[0]["id"] == "mem_old"
    assert "similarity" in results[0]
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert "embedding" not in stored[0]
