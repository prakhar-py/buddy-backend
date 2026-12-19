"""SQLite connections, schema and activity history."""

import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime

from zoneinfo import ZoneInfo

from backend.config import folder

IST = ZoneInfo("Asia/Kolkata")


def clock():
    return datetime.now(IST)


def uid():
    return secrets.token_hex(12)


@contextmanager
def db():
    conn = sqlite3.connect(folder() / "buddy.sqlite3", timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init():
    with db() as c:
        c.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS chips(
          session TEXT, id TEXT, kind TEXT, title TEXT, day TEXT, details TEXT,
          related TEXT, version INTEGER, changed TEXT, source TEXT, PRIMARY KEY(session,id));
        CREATE INDEX IF NOT EXISTS calendar ON chips(session,day);
        CREATE TABLE IF NOT EXISTS actions(
          session TEXT, id TEXT, kind TEXT, body TEXT, state TEXT, created TEXT, PRIMARY KEY(session,id));
        CREATE TABLE IF NOT EXISTS calls(
          session TEXT, id TEXT PRIMARY KEY, request_id TEXT, at TEXT, operation TEXT, provider TEXT,
          model TEXT, status TEXT, input_tokens INTEGER, output_tokens INTEGER, cached_input_tokens INTEGER,
          latency_ms INTEGER, cost_usd REAL, fx REAL);
        CREATE INDEX IF NOT EXISTS billing ON calls(session,at);
        CREATE TABLE IF NOT EXISTS reviews(session TEXT,id TEXT PRIMARY KEY,body TEXT,state TEXT,at TEXT);
        CREATE TABLE IF NOT EXISTS chat_turns(
          seq INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT NOT NULL, request_id TEXT NOT NULL,
          at TEXT NOT NULL, language TEXT NOT NULL, user_text TEXT NOT NULL, assistant_text TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS chat_session_order ON chat_turns(session,seq);
        CREATE TABLE IF NOT EXISTS activity(session TEXT, at TEXT, operation TEXT, ref TEXT);
        """)


def record(c, sid, op, ref):
    c.execute(
        "INSERT INTO activity VALUES(?,?,?,?)", (sid, clock().isoformat(), op, ref)
    )


def history(sid):
    with db() as c:
        return [
            dict(r)
            for r in c.execute(
                "SELECT at,operation,ref FROM activity WHERE session=? ORDER BY rowid DESC LIMIT 100",
                (sid,),
            )
        ]
