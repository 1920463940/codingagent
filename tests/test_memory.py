from memory import Memory


def test_add_and_search():
    memory = Memory()
    memory.add("")
    memory.add("Fixed Calculator")
    memory.add("Added tests")
    memory.add("calculator docs")
    assert memory.search("CALCULATOR") == ["Fixed Calculator", "calculator docs"]
    assert memory.search("", limit=2) == ["Added tests", "calculator docs"]
    assert memory.search("", limit=0) == []

