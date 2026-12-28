import tempfile
from pathlib import Path
from types import SimpleNamespace

import chromadb
import ollama
from streamlit.testing.v1 import AppTest

import common
import history

calls = []


def chat(messages, **_):
    system, prompt = messages[0]["content"], messages[-1]["content"]
    kind = "same" if "Two questions" in system else "notes" if "excerpts" in system else "code"
    calls.append(kind)
    text = {"same": "yes" if "2. Explain" in prompt else "no", "code": "```java\n```",
            "notes": "- Your notes don't cover this." if "tax" in prompt else "- LIFO"}[kind]
    return [{"message": {"content": text}}]


ollama.chat = chat
ollama.list = lambda: SimpleNamespace(models=[SimpleNamespace(model="m")])
common.embed = lambda texts, kind: [[0.0, 1.0] if "France" in t else [1.0, 0.0] for t in texts]
col = chromadb.EphemeralClient().get_or_create_collection("app", metadata={"hnsw:space": "cosine"})
col.add(ids=["1"], documents=["f.txt\nA stack is LIFO"], embeddings=[[1.0, 0.0]], metadatas=[{"file": "f.txt", "page": ""}])
common.collection = lambda: col

with tempfile.TemporaryDirectory() as tmp:
    history.DB = Path(tmp) / "test.db"
    page = AppTest.from_file("app.py", default_timeout=30).run()

    def ask(question):
        calls.clear()
        page.chat_input[0].set_value(question).run()
        assert not page.exception
        return history.load(page.session_state.chat)[-1]

    for question, used in [("Capital of France?", []), ("Income tax?", ["notes"])]:
        answer = ask(question)
        assert calls == used and "Java code" not in answer["content"] and not answer["sources"], "must refuse and stop"

    first = ask("What is a stack?")
    assert calls == ["notes", "code"] and first["sources"], "refusals must not be reused"
    again = ask("Explain a stack")
    assert calls == ["same"] and first["content"] in again["content"] and again["sources"] == first["sources"]
    ask("what is a stack?")
    assert calls == [], "the identical question needs no model call"
    ask("Why not a stack?")
    assert calls == ["same", "notes", "code"], "a lookalike must get its own answer"
    ask("Explain it")
    assert calls == ["notes", "code"], "a follow-up must not reuse an answer"
print("ok")
