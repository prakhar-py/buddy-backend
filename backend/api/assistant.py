import os
import re
from typing import Literal

from fastapi import (
    APIRouter,
    HTTPException,
)
from pydantic import Field

from backend.api.common import ID, TIME, Base, Lang, guard, ok
from backend.integrations import groq, shortcuts, weather
from backend.storage import actions, database, memory
from backend.storage import usage as ledger

router = APIRouter()


@router.get("/capabilities")
def capabilities():
    return ok(
        {
            "groq": bool(os.getenv("GROQ_API_KEY")),
            "lens": bool(os.getenv("SERPAPI_API_KEY")),
            "currencies": {"USD_INR": float(os.getenv("USD_INR", "90"))},
            "weather_cities": list(weather.CITIES),
            "shortcuts": ["Buddy Offer", "Buddy Daily"],
            "audio": os.getenv("ENABLE_AUDIO") == "1",
            "nightly": bool(os.getenv("NIGHTLY_SESSION")),
            "timezone": "Asia/Kolkata",
        }
    )


def shopping_reply(sid, lang):
    reasons = memory.shopping_context(sid)
    names = " · ".join(x["title"] for x in reasons)
    intro = {
        "hi": "शॉपिंग मोड चालू है।",
        "en": "Shopping mode is on.",
        "hinglish": "Shopping mode on hai.",
    }[lang]
    recall = {
        "hi": "आपकी सूची में है",
        "en": "On your list",
        "hinglish": "Aapki list mein hai",
    }[lang]
    msg = intro
    if names:
        msg += f" {recall} — {names}."
        if reasons[0]["kind"] == "trip":
            msg += " " + reasons[0]["date"]
    return dict(type="shopping", message=msg, reasons=reasons, mode="shopping")


class Turn(Base):
    intent: Literal[
        "ask",
        "answer",
        "shopping_start",
        "shopping_stop",
        "reminder",
        "weather",
        "recall",
    ] = "ask"
    text: str = Field("", max_length=1000)
    language: Lang = "en"
    city: str = Field("", max_length=32)
    time: str | None = Field(None, pattern=TIME)
    # Existing client compatibility. Never forward entire messages or memory arrays.
    input: dict = Field(default_factory=dict)
    context: dict = Field(default_factory=dict)
    available_actions: list = Field(default_factory=list)
    available_workflows: list = Field(default_factory=list)
    recent_messages: list = Field(default_factory=list)
    memories: list = Field(default_factory=list)


@router.post("/turn")
@router.post("/llm/process", include_in_schema=False)
async def turn(x: Turn):
    sid, rid = x.session_id, x.request_id
    text = x.text or x.input.get("text", "")
    if not isinstance(text, str) or len(text) > 1000:
        raise HTTPException(422, "Invalid utterance.")
    if str(x.input.get("type", "text")).strip().lower() not in ("text", "voice"):
        return ok(
            {
                "type": "observation",
                "message": "Camera text is read-only.",
                "actions": [],
            }
        )
    guard(text)
    if x.intent == "shopping_start":
        return ok(shopping_reply(sid, x.language))
    if x.intent == "shopping_stop":
        return ok(dict(type="answer", mode="normal", message="Shopping mode off."))
    if x.intent == "reminder":
        if not x.time:
            return ok(dict(type="clarification", message="What time each day?"))
        return ok(
            dict(
                type="confirmation",
                message=f"Review a daily reminder at {x.time}?",
                action=actions.propose(
                    sid, "daily_reminder", {"time": x.time, "timezone": "Asia/Kolkata"}
                ),
            )
        )
    if x.intent == "recall":
        hits = memory.memories(sid, query=text.strip())[:6] if text.strip() else []
        msg = (
            " · ".join(r["title"] for r in hits)
            or {
                "en": "I don’t know.",
                "hi": "मुझे नहीं पता।",
                "hinglish": "Mujhe nahi pata.",
            }[x.language]
        )
        return ok(dict(type="answer", message=msg, reasons=hits))
    if x.intent == "weather":
        if x.city not in weather.CITIES:
            raise HTTPException(422, "Choose one of the supported cities.")
        data, meta = await ledger.tracked(
            sid,
            rid,
            "weather",
            "Open-Meteo",
            "forecast",
            lambda: weather.lookup(x.city, x.language),
        )
        return ok(dict(type="weather", **data), **meta)
    if not text:
        raise HTTPException(422, "Supply public question text.")
    guard(text)
    if re.search(r"(?<!\d)\d{4,8}(?!\d)", text):
        raise HTTPException(422, "Keep numeric codes on the phone.")
    ctx = {
        "language": x.language,
        "today": str(database.clock().date()),
        "timezone": "Asia/Kolkata",
    }
    respond = groq.answer if x.intent == "answer" else groq.plan
    plan, meta = await ledger.tracked(
        sid,
        rid,
        "reason",
        "groq",
        os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
        lambda: respond(text, ctx),
    )
    intent = plan["intent"]
    if intent == "shopping_start":
        return ok(shopping_reply(sid, x.language), **meta)
    if intent == "recall":
        return ok(
            dict(type="clarification", message="Check phone memory for this fact."),
            **meta,
        )
    if intent == "remember":
        guard(plan["title"])
        return ok(
            dict(
                type="memory_proposal",
                message=plan["message"],
                chip=dict(
                    kind=plan["kind"],
                    title=plan["title"],
                    date=plan["date"] or ctx["today"],
                ),
            ),
            **meta,
        )
    if intent == "reminder" and plan["time"] and plan["daily"]:
        action = actions.propose(
            sid, "daily_reminder", {"time": plan["time"], "timezone": "Asia/Kolkata"}
        )
        return ok(
            dict(
                type="confirmation",
                message=f"Review a daily reminder at {plan['time']}?",
                action=action,
            ),
            **meta,
        )
    return ok(
        dict(
            type="clarification" if intent in ("clarify", "reminder") else "answer",
            message=plan["message"],
        ),
        **meta,
    )


class Decision(Base):
    status: Literal["approved", "cancelled", "opened", "verified", "failed"]


@router.post("/actions/{action_id}")
def decide(action_id: ID, x: Decision):
    return ok(
        actions.transition(x.session_id, action_id, x.status, shortcuts.make_handoff)
    )


@router.get("/usage")
def usage(session_id: ID = "main"):
    return ok(ledger.billing(session_id))


@router.get("/activity")
def activity(session_id: ID = "main"):
    return ok(database.history(session_id))
