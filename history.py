"""Chats and reusable answers saved in a local SQLite file (history.db)."""
import json
import math
import sqlite3
from contextlib import closing
from pathlib import Path

DB = Path(__file__).parent / "history.db"


def _connect():
    con = sqlite3.connect(DB)
    con.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, chat TEXT, role TEXT, content TEXT, sources TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS answers (id INTEGER PRIMARY KEY, model TEXT, question TEXT, vector TEXT, answer TEXT, sources TEXT)")
    return con


def save(chat, messages):
    with closing(_connect()) as con, con:
        con.executemany("INSERT INTO messages (chat, role, content, sources) VALUES (?, ?, ?, ?)",
                        [(chat, m["role"], m["content"], json.dumps(m.get("sources") or [])) for m in messages])


def load(chat):
    with closing(_connect()) as con:
        rows = con.execute("SELECT role, content, sources FROM messages WHERE chat = ? ORDER BY id", (chat,)).fetchall()
    return [{"role": r, "content": c, "sources": json.loads(s)} for r, c, s in rows]


def chats():
    """Return [(chat, first question)], most recently used first."""
    with closing(_connect()) as con:
        return con.execute("SELECT m.chat, m.content FROM messages m "
                           "JOIN (SELECT MIN(id) AS first, MAX(id) AS last FROM messages GROUP BY chat) g "
                           "ON m.id = g.first ORDER BY g.last DESC").fetchall()


def remember(model, question, vector, answer, sources):
    with closing(_connect()) as con, con:
        con.execute("INSERT INTO answers (model, question, vector, answer, sources) VALUES (?, ?, ?, ?, ?)",
                    (model, question, json.dumps(vector), answer, json.dumps(sources)))


def closest(model, vector):
    """Return (distance, question, answer, sources) of the most similar answered question, or None."""
    # shortcut: compares against every saved answer; use a vector index past a few thousand
    with closing(_connect()) as con:
        rows = con.execute("SELECT vector, question, answer, sources FROM answers WHERE model = ?", (model,)).fetchall()
    # the embedding model returns unit vectors, so 1 - dot product is the cosine distance
    scored = [(1 - math.sumprod(vector, json.loads(v)), q, a, s) for v, q, a, s in rows]
    if not scored:
        return None
    distance, question, answer, sources = min(scored)
    return distance, question, answer, json.loads(sources)


def forget():
    """Drop all reusable answers: they may be outdated once the indexed files change."""
    with closing(_connect()) as con, con:
        con.execute("DELETE FROM answers")
