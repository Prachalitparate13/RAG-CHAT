"""Chats saved in a local SQLite file (history.db)."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

DB = Path(__file__).parent / "history.db"


def _connect():
    con = sqlite3.connect(DB)
    con.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, chat TEXT, role TEXT, content TEXT, sources TEXT)")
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
