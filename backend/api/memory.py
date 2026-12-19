import json
from datetime import date as Date
from typing import Literal

from fastapi import (
    APIRouter,
    HTTPException,
    Query,
)
from pydantic import Field

from backend.api.common import ID, Base, guard, ok
from backend.storage import database, memory

router = APIRouter()


class Chip(Base):
    kind: Literal[
        "trip",
        "shopping_item",
        "note",
        "event",
        "task",
        "preference",
        "expense",
        "purchase",
        "habit",
        "product",
    ]
    title: str = Field(min_length=1, max_length=240)
    date: Date = Field(default_factory=lambda: database.clock().date())
    details: dict = Field(default_factory=dict)
    related: list[ID] = Field(default_factory=list, max_length=15)
    version: int | None = None


def put_chip(x, i, edit):
    details = json.dumps(x.details, ensure_ascii=False)
    if len(details) > 2048:
        raise HTTPException(422, "Keep details under 2048 characters.")
    guard(x.title, details)
    with database.db() as c:
        c.execute("BEGIN IMMEDIATE")
        if edit and not x.version:
            raise HTTPException(422, "Supply version to replace a memory.")
        result = memory.upsert(
            c,
            x.session_id,
            x.kind,
            x.title,
            x.date,
            x.details,
            x.related,
            i=i,
            expected=x.version if edit else None,
        )
    return ok(result)


@router.post("/memory")
def create_chip(x: Chip):
    return put_chip(x, x.request_id, False)


@router.put("/memory/{memory_id}")
def update_chip(memory_id: ID, x: Chip):
    return put_chip(x, memory_id, True)


@router.delete("/memory/{memory_id}")
def forget(memory_id: ID, session_id: ID = "main"):
    with database.db() as c:
        c.execute("BEGIN IMMEDIATE")
        memory.forget(c, session_id, memory_id)
    return ok({"forgotten": memory_id})


@router.get("/calendar")
def calendar(
    session_id: ID = "main",
    start: Date | None = None,
    end: Date | None = None,
    q: str = Query("", max_length=120),
    kind: str | None = None,
):
    if start and end and end < start:
        raise HTTPException(422, "Invalid date range.")
    days = {}
    for x in memory.memories(session_id, start, end, q, kind):
        days.setdefault(x["date"], []).append(x)
    return ok([dict(date=k, chips=v) for k, v in days.items()], timezone="Asia/Kolkata")
