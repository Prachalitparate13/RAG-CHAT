import tempfile
from pathlib import Path

import chromadb
from streamlit.testing.v1 import AppTest

import common
import history
import ingest

ingest.embed = lambda texts, kind: [[1.0, float(len(t))] for t in texts]  # no Ollama needed
col = chromadb.EphemeralClient().get_or_create_collection("test")
common.collection = lambda: col

with tempfile.TemporaryDirectory() as tmp:
    history.DB = Path(tmp) / "test.db"
    history.remember("m", "q", [1.0], "old answer", [])
    ingest.SAVED_DIR = Path(tmp) / "notes_path.txt"
    ingest.SAVED_DIR.write_text(tmp, encoding="utf-8")
    saved = Path(tmp) / "uploads" / "a.txt"

    page = AppTest.from_file("pages/Admin.py", default_timeout=30)
    page.secrets["admin_password"] = "right"
    page.run()
    page.text_input[0].set_value("wrong").run()
    assert page.error and not page.file_uploader, "a wrong password must not show the upload form"
    page.text_input[0].set_value("right").run()

    def upload(name, data):
        page.file_uploader[0].set_value([(name, data, "application/octet-stream")])
        page.button[0].click().run()
        assert not page.exception

    upload("../a.txt", b"old version of the file, long enough to keep")
    assert saved.exists() and "old" in col.get()["documents"][0]
    assert history.closest("m", [1.0]) is None, "new files must clear the saved answers"

    upload("a.txt", b"new version of the file, long enough to keep")
    assert ["new" in d for d in col.get()["documents"]] == [True], "the replaced version must leave the database"

    upload("broken.pdf", b"not a pdf")
    upload("photo.png", b"123")
    assert page.warning and [p.name for p in saved.parent.iterdir()] == ["a.txt"], "unreadable files must not be saved"
print("ok")
