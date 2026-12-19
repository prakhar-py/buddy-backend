"""SQLite store for a single user's isolated sessions and a text-free provider ledger."""

import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import HTTPException

IST = ZoneInfo("Asia/Kolkata")


def clock():
    return datetime.now(IST)


def uid():
    return secrets.token_hex(12)


def folder():
    path = Path(
        os.getenv("BUDDY_DATA_DIR", Path(__file__).parent / ".runtime")
    ).resolve()
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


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
        CREATE TABLE IF NOT EXISTS activity(session TEXT, at TEXT, operation TEXT, ref TEXT);
        """)


def record(c, sid, op, ref):
    c.execute(
        "INSERT INTO activity VALUES(?,?,?,?)", (sid, clock().isoformat(), op, ref)
    )


def chip(row):
    d = dict(row)
    d.pop("session")
    d["date"] = d.pop("day")
    for field in ("related", "details"):
        d[field] = json.loads(d[field])
    return d


def one(c, sid, i):
    r = c.execute("SELECT * FROM chips WHERE session=? AND id=?", (sid, i)).fetchone()
    if not r:
        raise HTTPException(404, "Memory not found.")
    return chip(r)


def upsert(
    c,
    sid,
    kind,
    title,
    day,
    details=None,
    related=None,
    source="user",
    i=None,
    expected=None,
):
    i = i or uid()
    serialized = (
        kind,
        title,
        str(day),
        json.dumps(details or {}, sort_keys=True),
        json.dumps(related or []),
    )
    row = c.execute("SELECT * FROM chips WHERE session=? AND id=?", (sid, i)).fetchone()
    if row:
        if serialized == tuple(row)[2:7]:
            return chip(row)
        if row["version"] != expected:
            raise HTTPException(
                409, "Memory changed. Refresh and retry with its latest version."
            )
    elif expected is not None:
        raise HTTPException(404, "Memory not found.")
    for ref in related or []:
        if ref == i:
            raise HTTPException(422, "Self link not allowed.")
        one(c, sid, ref)
    c.execute(
        "INSERT OR REPLACE INTO chips VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            sid,
            i,
            *serialized,
            row["version"] + 1 if row else 1,
            clock().isoformat(),
            source,
        ),
    )
    record(c, sid, "memory.update" if row else "memory.create", i)
    return one(c, sid, i)


def memories(sid, start=None, end=None, query="", kind=None):
    sql = "SELECT * FROM chips WHERE session=?"
    args = [sid]
    for field, value in [("day>=", start), ("day<=", end), ("kind=", kind)]:
        if value:
            sql += " AND " + field + "?"
            args.append(str(value))
    with db() as c:
        return [
            chip(r)
            for r in c.execute(sql + " ORDER BY day,changed", args)
            if query.casefold() in r["title"].casefold()
        ]


def forget(c, sid, i, replace=None):
    one(c, sid, i)
    c.execute("DELETE FROM chips WHERE session=? AND id=?", (sid, i))
    for row in c.execute("SELECT * FROM chips WHERE session=?", (sid,)).fetchall():
        d = chip(row)
        if i not in d["related"]:
            continue
        links = [k for k in d["related"] if k != i]
        if replace and replace != d["id"] and replace not in links:
            links.append(replace)
        c.execute(
            "UPDATE chips SET related=?,version=version+1,changed=? WHERE session=? AND id=?",
            (json.dumps(links), clock().isoformat(), sid, d["id"]),
        )
    for row in c.execute(
        "SELECT id,body FROM reviews WHERE session=? AND state='pending'", (sid,)
    ).fetchall():
        pair = json.loads(row["body"])
        if i in (pair["keep_id"], pair["duplicate_id"]):
            c.execute("UPDATE reviews SET state='stale' WHERE id=?", (row["id"],))
    c.execute("DELETE FROM actions WHERE session=? AND id=?", (sid, i))
    record(c, sid, "memory.forget", i)


def shopping_context(sid):
    today = clock().date()
    rows = memories(sid)
    trip = next(
        (
            r
            for r in rows
            if r["kind"] == "trip"
            and str(today) <= r["date"] <= str(today + timedelta(days=21))
        ),
        None,
    )
    items = [
        r
        for r in rows
        if r["kind"] == "shopping_item"
        and not r["details"].get("done")
        and (not r["related"] or trip and trip["id"] in r["related"])
    ]
    reasons = ([trip] if trip else []) + items[:5]
    return reasons


def propose(sid, kind, payload):
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute(
            "UPDATE actions SET state='expired' WHERE session=? AND state='pending' AND kind=?",
            (sid, kind),
        )
        i = uid()
        c.execute(
            "INSERT INTO actions VALUES(?,?,?,?,?,?)",
            (sid, i, kind, json.dumps(payload), "pending", clock().isoformat()),
        )
        record(c, sid, "action.proposed", i)
    return dict(
        id=i, kind=kind, status="pending", preview=payload, requires_confirmation=True
    )


def transition(sid, i, result, make):
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute(
            "SELECT * FROM actions WHERE session=? AND id=?", (sid, i)
        ).fetchone()
        if not r:
            raise HTTPException(404, "Unknown action.")
        state = r["state"]
        payload = json.loads(r["body"])
        if state == result:
            return dict(id=i, status=state, replayed=True)
        if state == "pending":
            if clock() - datetime.fromisoformat(r["created"]) > timedelta(minutes=15):
                raise HTTPException(409, "Expired. Propose the action again.")
            if result not in ("approved", "cancelled"):
                raise HTTPException(409, "Approve before handing off.")
        elif state == "approved":
            if result not in ("opened", "failed", "cancelled"):
                raise HTTPException(409, "Invalid handoff state.")
        elif state == "opened":
            if result not in ("verified", "failed", "cancelled"):
                raise HTTPException(409, "Already handed off.")
        else:
            raise HTTPException(409, "Action already closed.")
        out = dict(id=i, status=result, kind=r["kind"])
        if result == "approved":
            out["handoff"] = make(r["kind"], payload)
        if result in ("opened", "verified") or state == "opened":
            label = (
                "Daily reminder"
                if r["kind"] == "daily_reminder"
                else "Retailer listing"
            )
            title = (
                label
                + " · "
                + {
                    "verified": "user verified",
                    "opened": "opened for review",
                    "failed": "failed",
                    "cancelled": "cancelled",
                }[result]
            )
            prior = c.execute(
                "SELECT version FROM chips WHERE session=? AND id=?", (sid, i)
            ).fetchone()
            out["chip"] = upsert(
                c,
                sid,
                "action",
                title,
                clock().date(),
                {
                    "state": result,
                    "kind": r["kind"],
                    "time": payload.get("time", ""),
                    "merchant": payload.get("merchant", ""),
                },
                source="phone",
                i=i,
                expected=prior[0] if prior else None,
            )
        c.execute(
            "UPDATE actions SET state=? WHERE session=? AND id=?", (result, sid, i)
        )
        record(c, sid, "action." + result, i)
    return out


def history(sid):
    with db() as c:
        return [
            dict(r)
            for r in c.execute(
                "SELECT at,operation,ref FROM activity WHERE session=? ORDER BY rowid DESC LIMIT 100",
                (sid,),
            )
        ]


def billing(sid):
    with db() as c:
        calls = [
            dict(r)
            for r in c.execute(
                "SELECT * FROM calls WHERE session=? ORDER BY rowid", (sid,)
            )
        ]
    unknown = 0
    total = 0
    for row in calls:
        row.pop("session")
        if row["cost_usd"] is None:
            unknown += 1
            row["cost_inr"] = None
        else:
            total += row["cost_usd"] * row["fx"]
            row["cost_inr"] = round(row["cost_usd"] * row["fx"], 8)
        row["running_known_inr"] = round(total, 8)
    return dict(
        calls=calls,
        cloud_calls=len(calls),
        unknown_costs=unknown,
        known_inr=round(total, 8),
        total_inr=None if unknown else round(total, 8),
        under_one_rupee=None if unknown else total < 1,
        pricing="Estimates from published rates and configured USD_INR. Unknown charges excluded from known_inr.",
    )


async def tracked(sid, rid, operation, provider, model, fn):
    i = uid()
    start = time.monotonic()
    fx = float(os.getenv("USD_INR", "90"))
    with db() as c:
        c.execute(
            "INSERT INTO calls(session,id,request_id,at,operation,provider,model,status,fx) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                sid,
                i,
                rid,
                clock().isoformat(),
                operation,
                provider,
                model,
                "pending",
                fx,
            ),
        )
    meta = {"cost_usd": 0} if provider == "Open-Meteo" else {}
    status = "failed"
    try:
        result, meta = await fn()
        status = "ok"
        return result, dict(meta, call_id=i)
    finally:
        with db() as c:
            c.execute(
                "UPDATE calls SET status=?,input_tokens=?,output_tokens=?,cached_input_tokens=?,latency_ms=?,cost_usd=? WHERE id=?",
                (
                    status,
                    meta.get("input_tokens"),
                    meta.get("output_tokens"),
                    meta.get("cached_input_tokens"),
                    round((time.monotonic() - start) * 1000),
                    meta.get("cost_usd"),
                    i,
                ),
            )


def review(sid, items, pairs):
    by = {x["id"]: x for x in items}
    pending = []
    with db() as c:
        for p in pairs:
            a, b = by[p["keep_id"]], by[p["duplicate_id"]]
            if (a["date"], a["kind"], a["details"], a["related"]) != (
                b["date"],
                b["kind"],
                b["details"],
                b["related"],
            ):
                continue
            doc = dict(**p, versions=[a["version"], b["version"]])
            key = json.dumps(doc, sort_keys=True)
            old = c.execute(
                "SELECT id,state FROM reviews WHERE session=? AND body=?", (sid, key)
            ).fetchone()
            if old and old["state"] != "pending":
                continue
            i = old["id"] if old else uid()
            if not old:
                c.execute(
                    "INSERT INTO reviews VALUES(?,?,?,'pending',?)",
                    (sid, i, key, clock().isoformat()),
                )
            pending.append(dict(id=i, **doc))
    return pending


def resolve(sid, i, apply):
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute(
            "SELECT * FROM reviews WHERE session=? AND id=? AND state='pending'",
            (sid, i),
        ).fetchone()
        if not r:
            raise HTTPException(409, "Review unavailable or already decided.")
        p = json.loads(r["body"])
        if apply:
            a, b = one(c, sid, p["keep_id"]), one(c, sid, p["duplicate_id"])
            if [a["version"], b["version"]] != p["versions"]:
                raise HTTPException(409, "Stale review.")
            forget(c, sid, b["id"], a["id"])
        state = "accepted" if apply else "rejected"
        c.execute("UPDATE reviews SET state=? WHERE id=?", (state, i))
        record(c, sid, "review." + state, i)
        return dict(id=i, status=state)
