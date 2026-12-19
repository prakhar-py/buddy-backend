import os
import time

from backend.storage import database


def billing(sid):
    with database.db() as c:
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
    i = database.uid()
    start = time.monotonic()
    fx = float(os.getenv("USD_INR", "90"))
    with database.db() as c:
        c.execute(
            "INSERT INTO calls(session,id,request_id,at,operation,provider,model,status,fx) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                sid,
                i,
                rid,
                database.clock().isoformat(),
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
        with database.db() as c:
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
