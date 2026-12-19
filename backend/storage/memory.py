import json
from datetime import timedelta

from fastapi import HTTPException

from backend.storage import database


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
    i = i or database.uid()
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
            database.clock().isoformat(),
            source,
        ),
    )
    database.record(c, sid, "memory.update" if row else "memory.create", i)
    return one(c, sid, i)


def memories(sid, start=None, end=None, query="", kind=None):
    sql = "SELECT * FROM chips WHERE session=?"
    args = [sid]
    for field, value in [("day>=", start), ("day<=", end), ("kind=", kind)]:
        if value:
            sql += " AND " + field + "?"
            args.append(str(value))
    with database.db() as c:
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
            (json.dumps(links), database.clock().isoformat(), sid, d["id"]),
        )
    for row in c.execute(
        "SELECT id,body FROM reviews WHERE session=? AND state='pending'", (sid,)
    ).fetchall():
        pair = json.loads(row["body"])
        if i in (pair["keep_id"], pair["duplicate_id"]):
            c.execute("UPDATE reviews SET state='stale' WHERE id=?", (row["id"],))
    c.execute("DELETE FROM actions WHERE session=? AND id=?", (sid, i))
    database.record(c, sid, "memory.forget", i)


def shopping_context(sid):
    today = database.clock().date()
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


def review(sid, items, pairs):
    by = {x["id"]: x for x in items}
    pending = []
    with database.db() as c:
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
            i = old["id"] if old else database.uid()
            if not old:
                c.execute(
                    "INSERT INTO reviews VALUES(?,?,?,'pending',?)",
                    (sid, i, key, database.clock().isoformat()),
                )
            pending.append(dict(id=i, **doc))
    return pending


def resolve(sid, i, apply):
    with database.db() as c:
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
        database.record(c, sid, "review." + state, i)
        return dict(id=i, status=state)


def pending_reviews(sid):
    with database.db() as c:
        return [
            dict(id=r["id"], **json.loads(r["body"]))
            for r in c.execute(
                "SELECT * FROM reviews WHERE session=? AND state='pending'", (sid,)
            )
        ]
