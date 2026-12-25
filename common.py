from pathlib import Path

import chromadb
import ollama

DB_DIR = Path(__file__).parent / "db"
CHAT_MODEL = "qwen2.5:3b"  # default; any installed model can be picked in the sidebar
EMBED_MODEL = "nomic-embed-text"


def collection():
    client = chromadb.PersistentClient(str(DB_DIR), settings=chromadb.Settings(anonymized_telemetry=False))
    return client.get_or_create_collection("notes", metadata={"hnsw:space": "cosine"})


def embed(texts, kind):
    # nomic-embed-text expects a task prefix: search_document or search_query
    return ollama.embed(model=EMBED_MODEL, input=[f"{kind}: {t}" for t in texts])["embeddings"]
