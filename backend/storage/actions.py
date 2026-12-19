import json
from datetime import datetime, timedelta

from fastapi import HTTPException

from backend.storage import database, memory


def propose(sid, kind, payload):
    with database.db() as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute(
            "UPDATE actions SET state='expired' WHERE session=? AND state='pending' AND kind=?",
            (sid, kind),
        )
        i = database.uid()
        c.execute(
            "INSERT INTO actions VALUES(?,?,?,?,?,?)",
            (
                sid,
                i,
                kind,
                json.dumps(payload),
                "pending",
                database.clock().isoformat(),
            ),
        )
        database.record(c, sid, "action.proposed", i)
    return dict(
        id=i, kind=kind, status="pending", preview=payload, requires_confirmation=True
    )


def transition(sid, i, result, make):
    with database.db() as c:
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
            if database.clock() - datetime.fromisoformat(r["created"]) > timedelta(
                minutes=15
            ):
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
            out["chip"] = memory.upsert(
                c,
                sid,
                "action",
                title,
                database.clock().date(),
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
        database.record(c, sid, "action." + result, i)
    return out
