from agentflow import memory


def test_split_text_keeps_every_word_and_the_size_limit():
    text = "short one\n\n" + "word " * 500 + "\n\nlast one"
    chunks = memory.split_text(text, size=200)
    assert all(len(chunk) <= 200 for chunk in chunks)
    assert " ".join(chunks).split() == text.split()


def test_adding_a_document_again_replaces_it():
    memory.add_document("notes.md", ["Old budget figures\n\n" + "filler words " * 200])
    memory.add_document("notes.md", ["New budget figures"])
    assert [match.text for match in memory.search_documents("budget figures")] == [
        "New budget figures"
    ]
    assert [document.name for document in memory.list_documents()] == ["notes.md"]


def test_unrelated_memories_are_not_recalled():
    memory.remember("1", "Plan a trip to Goa", "Take the train", [])
    assert "Take the train" in memory.recall("Plan a cheap trip to Goa")[0]
    assert memory.recall("Explain quantum chips") == []
