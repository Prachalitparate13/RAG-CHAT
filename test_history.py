import tempfile
from pathlib import Path

import history

with tempfile.TemporaryDirectory() as tmp:
    history.DB = Path(tmp) / "test.db"
    assert history.chats() == []
    history.save("a", [{"role": "user", "content": "first?"},
                       {"role": "assistant", "content": "yes", "sources": [("text", {"file": "f"})]}])
    history.save("b", [{"role": "user", "content": "second?"}])
    history.save("a", [{"role": "user", "content": "more?"}])
    assert history.chats() == [("a", "first?"), ("b", "second?")]
    assert [m["content"] for m in history.load("a")] == ["first?", "yes", "more?"]
    assert history.load("a")[1]["sources"] == [["text", {"file": "f"}]]
    assert history.closest("m", [1.0, 0.0]) is None
    history.remember("m", "near", [1.0, 0.0], "A", [("text", {"file": "f"})])
    history.remember("m", "far", [0.0, 1.0], "B", [])
    assert history.closest("m", [1.0, 0.0]) == (0.0, "near", "A", [["text", {"file": "f"}]])
    assert history.closest("other model", [1.0, 0.0]) is None
print("ok")
