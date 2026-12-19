"""One row per completed exchange. Scope all reads to one conversation."""

from backend.storage import database


def append(session, request_id, user, reply, language="en"):
    with database.db() as conn:
        conn.execute(
            """INSERT INTO chat_turns(session, request_id, at, language, user_text, assistant_text)
               VALUES(?, ?, ?, ?, ?, ?)""",
            (session, request_id, database.clock().isoformat(), language, user, reply),
        )


def messages(session, limit=100, before=None):
    with database.db() as conn:
        rows = conn.execute(
            """SELECT seq, request_id, at, language, user_text, assistant_text
               FROM chat_turns WHERE session=? AND (? IS NULL OR seq < ?)
               ORDER BY seq DESC LIMIT ?""",
            (session, before, before, limit),
        ).fetchall()
    return [
        {
            "id": f"{row['seq']}-{role}",
            "seq": row["seq"],
            "request_id": row["request_id"],
            "created_at": row["at"],
            "language": row["language"],
            "role": role,
            "text": row[role + "_text"],
        }
        for row in reversed(rows)
        for role in ("user", "assistant")
    ]


def context(session):
    # A full 15-turn demo fits. Bound the prompt separately from the durable log.
    recent = []
    remaining = 10000
    for row in reversed(messages(session, limit=24)):
        text = row["text"]
        if len(text) > remaining:
            break
        recent.append({"role": row["role"], "content": text})
        remaining -= len(text)
    if recent and recent[-1]["role"] == "assistant":
        recent.pop()
    return list(reversed(recent))
