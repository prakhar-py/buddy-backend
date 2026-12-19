import asyncio
import json
import os

from fastapi import (
    APIRouter,
    HTTPException,
)
from pydantic import Field

from backend import config
from backend.api.common import ID, Base, guard, ok
from backend.integrations import groq
from backend.storage import database, memory
from backend.storage import usage as ledger

router = APIRouter()


class Audit(Base):
    cloud: bool = False
    memory_ids: list[ID] = Field(default_factory=list, max_length=40)


@router.post("/audit")
async def audit(x: Audit):
    sid = x.session_id
    records = [
        r
        for r in memory.memories(sid)
        if r["kind"] in ("trip", "shopping_item", "note", "event", "task", "preference")
        and (not x.memory_ids or r["id"] in x.memory_ids)
    ]
    pairs = []
    meta = {"model": "exact_duplicate"}
    if x.cloud:
        if not x.memory_ids:
            raise HTTPException(422, "Explicitly select the memories to submit.")
        keep = [{k: r[k] for k in ("id", "kind", "title", "date")} for r in records]
        guard(*[r["title"] for r in records])
        events = [
            {"operation": e["operation"], "ref": e["ref"]}
            for e in database.history(sid)
            if e["ref"] in x.memory_ids
        ]
        if len(keep) > 1:
            pairs, meta = await ledger.tracked(
                sid,
                x.request_id,
                "audit",
                "groq",
                os.getenv("GROQ_AUDIT_MODEL", "openai/gpt-oss-120b"),
                lambda: groq.audit(keep, events),
            )
    else:
        seen = {}
        for item in records:
            key = (
                item["kind"],
                item["date"],
                " ".join(item["title"].casefold().split()),
                json.dumps(item["details"], sort_keys=True),
            )
            if key in seen:
                pairs.append(
                    dict(
                        keep_id=seen[key],
                        duplicate_id=item["id"],
                        reason="Same title, date and fields.",
                    )
                )
            else:
                seen[key] = item["id"]
    proposals = memory.review(sid, records, pairs)
    return ok(dict(proposals=proposals, examined=len(records)), **meta)


@router.get("/audit")
def pending(session_id: ID = "main"):
    return ok(memory.pending_reviews(session_id))


class Resolution(Base):
    accept: bool


@router.post("/audit/{review_id}")
def resolve(review_id: ID, x: Resolution):
    return ok(memory.resolve(x.session_id, review_id, x.accept))


async def nightly():
    # Local duplicate check once after 02:00 IST. An optional explicit allowlist enables cloud review.
    while True:
        now = database.clock()
        marker = config.folder() / "last-nightly"
        if now.hour >= 2 and (
            not marker.is_file() or marker.read_text() != str(now.date())
        ):
            try:
                ids = list(filter(None, os.getenv("NIGHTLY_IDS", "").split(",")))
                sid = os.environ["NIGHTLY_SESSION"]
                await audit(Audit(session_id=sid, cloud=bool(ids), memory_ids=ids))
                marker.write_text(str(now.date()))
            except Exception:
                # No unbounded charge retries for a failing cloud provider.
                marker.write_text(str(now.date()))
                print("Nightly review failed. Inspect usage and run /audit manually.")
        await asyncio.sleep(300)
