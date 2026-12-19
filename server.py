"""Buddy API. No frontend, no agent loop and no direct device execution."""

import argparse
import asyncio
import io
import json
import os
import re
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager
from datetime import date as Date
from pathlib import Path
from typing import Annotated, Literal

from dotenv import load_dotenv
from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
import actions
import ocr
import providers
import shopping
import storage as st
import weather

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
ID = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,80}$")]
Lang = Literal["en", "hi", "hinglish"]
TIME = r"^(?:[01]\d|2[0-3]):[0-5]\d$"
SECRET = re.compile(
    r"(?i)(?<!\w)(?:p[.\s-]*i[.\s-]*n|o[.\s-]*t[.\s-]*p|pass\s*(?:word|code)|cvv|secret code|bank code|one.time (?:code|password)|access token)(?!\w)|पिन|ओटीपी|पासवर्ड|gsk_|(?:\d[\s-]?){10}"
)


def guard(*parts):
    if SECRET.search(" ".join(str(p) for p in parts)):
        raise HTTPException(422, "Handle private facts on the phone only.")


def load_config():
    p = st.folder()
    if not os.getenv("GROQ_API_KEY") and (p / "groq.key").is_file():
        os.environ["GROQ_API_KEY"] = (p / "groq.key").read_text().strip()
    token = os.getenv("BUDDY_TOKEN")
    if not token:
        keyfile = p / "client.token"
        if not keyfile.exists():
            keyfile.touch(mode=0o600, exist_ok=False)
            keyfile.write_text(secrets.token_urlsafe(24))
        token = keyfile.read_text().strip()
    if len(token) < 20:
        raise RuntimeError("Set BUDDY_TOKEN to at least 20 characters.")
    if not 0 < float(os.getenv("USD_INR", "90")) < 1000:
        raise RuntimeError("Invalid USD_INR")
    return token


@asynccontextmanager
async def lifespan(app):
    app.state.token = load_config()
    app.state.limiter = deque()
    st.init()
    task = asyncio.create_task(nightly()) if os.getenv("NIGHTLY_SESSION") else None
    try:
        yield
    finally:
        if task:
            task.cancel()


app = FastAPI(title="Buddy assistant", version="1.0.0", lifespan=lifespan)
bearer = HTTPBearer(auto_error=False)


@app.middleware("http")
async def handle(request: Request, call_next):
    if request.method in ("POST", "PUT", "PATCH"):
        size = request.headers.get("content-length")
        if size and (len(size) > 9 or not size.isdigit() or int(size) > 9_000_000):
            return JSONResponse({"success": False, "error": "Body too large."}, 413)
        if not size and request.headers.get("transfer-encoding"):
            return JSONResponse(
                {"success": False, "error": "Send a Content-Length header."}, 411
            )
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


def auth(
    request: Request, token: HTTPAuthorizationCredentials | None = Depends(bearer)
):
    if not token or not secrets.compare_digest(
        token.credentials.encode(), app.state.token.encode()
    ):
        raise HTTPException(401, "Missing or invalid Buddy token.")
    if request.method == "POST":
        q = app.state.limiter
        t = time.monotonic()
        while q and t - q[0] > 60:
            q.popleft()
        if len(q) >= 90:
            raise HTTPException(429, "Please wait before retrying.")
        q.append(t)


api = APIRouter(prefix="/api/v1", dependencies=[Depends(auth)])


@app.exception_handler(HTTPException)
async def http_error(request, e):
    return JSONResponse(
        {"success": False, "error": e.detail}, status_code=e.status_code
    )


@app.exception_handler(RequestValidationError)
async def validation_error(request, e):
    return JSONResponse(
        {
            "success": False,
            "error": "Check request fields.",
            "fields": [list(x["loc"]) for x in e.errors()],
        },
        422,
    )


@app.exception_handler(actions.ActionError)
async def action_error(request, e):
    return JSONResponse({"success": False, "error": str(e)}, 422)


@app.exception_handler(providers.ProviderError)
@app.exception_handler(weather.WeatherError)
@app.exception_handler(shopping.ShoppingError)
async def upstream_error(request, e):
    return JSONResponse({"success": False, "error": str(e)}, 502)


def ok(data, **meta):
    return {"success": True, "data": data, "meta": meta}


@app.get("/health")
def health():
    return {"ok": True, "version": "1.0"}


@api.get("/capabilities")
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


class Base(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    session_id: ID = "main"
    request_id: ID = Field(default_factory=st.uid)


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
    date: Date = Field(default_factory=lambda: st.clock().date())
    details: dict = Field(default_factory=dict)
    related: list[ID] = Field(default_factory=list, max_length=15)
    version: int | None = None


def put_chip(x, i, edit):
    details = json.dumps(x.details, ensure_ascii=False)
    if len(details) > 2048:
        raise HTTPException(422, "Keep details under 2048 characters.")
    guard(x.title, details)
    with st.db() as c:
        c.execute("BEGIN IMMEDIATE")
        if edit and not x.version:
            raise HTTPException(422, "Supply version to replace a memory.")
        result = st.upsert(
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


@api.post("/memory")
def create_chip(x: Chip):
    return put_chip(x, x.request_id, False)


@api.put("/memory/{memory_id}")
def update_chip(memory_id: ID, x: Chip):
    return put_chip(x, memory_id, True)


@api.delete("/memory/{memory_id}")
def forget(memory_id: ID, session_id: ID = "main"):
    with st.db() as c:
        c.execute("BEGIN IMMEDIATE")
        st.forget(c, session_id, memory_id)
    return ok({"forgotten": memory_id})


@api.get("/calendar")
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
    for x in st.memories(session_id, start, end, q, kind):
        days.setdefault(x["date"], []).append(x)
    return ok([dict(date=k, chips=v) for k, v in days.items()], timezone="Asia/Kolkata")


def shopping_reply(sid, lang):
    reasons = st.shopping_context(sid)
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
        "ask", "shopping_start", "shopping_stop", "reminder", "weather", "recall"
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


@api.post("/turn")
@api.post("/llm/process", include_in_schema=False)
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
                action=st.propose(
                    sid, "daily_reminder", {"time": x.time, "timezone": "Asia/Kolkata"}
                ),
            )
        )
    if x.intent == "recall":
        hits = st.memories(sid, query=text.strip())[:6] if text.strip() else []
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
        data, meta = await st.tracked(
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
        "today": str(st.clock().date()),
        "timezone": "Asia/Kolkata",
    }
    plan, meta = await st.tracked(
        sid,
        rid,
        "reason",
        "groq",
        os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
        lambda: providers.plan(text, ctx),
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
        action = st.propose(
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


@api.post("/actions/{action_id}")
def decide(action_id: ID, x: Decision):
    return ok(st.transition(x.session_id, action_id, x.status, actions.make_handoff))


@api.get("/usage")
def usage(session_id: ID = "main"):
    return ok(st.billing(session_id))


@api.get("/activity")
def activity(session_id: ID = "main"):
    return ok(st.history(session_id))


# Camera data never enters the conversation router. OCR has no action or memory capability.
def jpeg(data):
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as raw:
            if raw.width * raw.height > 25_000_000:
                raise ValueError
            raw.thumbnail((1600, 1600))
            im = ImageOps.exif_transpose(raw).convert("RGB")
            for q in (88, 76, 64, 52, 40):
                out = io.BytesIO()
                im.save(out, format="JPEG", quality=q)
                if out.tell() <= 500_000:
                    return out.getvalue()
                im.thumbnail(
                    (max(400, int(im.width * 0.85)), max(400, int(im.height * 0.85)))
                )
    except (Image.DecompressionBombError, UnidentifiedImageError, ValueError, OSError):
        pass
    raise HTTPException(422, "Upload a smaller JPEG, PNG or WebP crop.")


@api.post("/camera/read")
async def read(file: UploadFile = File(...)):
    data = await asyncio.to_thread(jpeg, await file.read())
    try:
        value = await ocr.read_text(data)
    except ocr.OCRError as e:
        raise HTTPException(422, str(e)) from None
    return ok(
        {
            "type": "observation",
            "text": value,
            "message": "Read only. No actions taken.",
            "actions": [],
        },
        route="mac_vision",
    )


class Product(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    brand: str = Field("", max_length=80)
    sku: str = Field("", max_length=80)
    price_paise: int = Field(0, ge=0, le=1_000_000_000, strict=True)


class Comparison(Base):
    product: Product
    offers: list[dict] = Field(default_factory=list, max_length=60)


def catalogue():
    path = st.folder() / "offers.json"
    if not path.exists():
        return []
    try:
        items = json.loads(path.read_text())
        if not isinstance(items, list) or not all(isinstance(v, dict) for v in items):
            raise ValueError
        return items[:500]
    except (OSError, ValueError):
        raise HTTPException(500, "Invalid local offers.json.") from None


def report(sid, product, offers, source):
    result = shopping.compare(product, offers)
    best = result["best"]
    action = None
    if best and result["savings_paise"] > 0:
        action = st.propose(
            sid,
            "open_offer",
            {
                "url": best["url"],
                "merchant": best["merchant"],
                "price_paise": best["price_paise"],
                "savings_paise": result["savings_paise"],
            },
        )
    if source != "lens" and best:
        result["message"] = "From the supplied listings. " + result["message"]
    if not product.get("price_paise"):
        result["message"] = "Check the store price. " + result["message"]
    return {
        "type": "comparison",
        "product": product,
        "source": source,
        "action": action,
        "search_links": shopping.search_links(product),
        "reasons": st.shopping_context(sid),
        **result,
    }


@api.post("/shopping/compare")
def compare(x: Comparison):
    product = x.product.model_dump()
    guard(product["title"], product["brand"])
    return ok(
        report(
            x.session_id,
            product,
            x.offers or catalogue(),
            "provided" if x.offers else "catalogue",
        )
    )


async def lens_step(sid, rid, op, fn):
    async def step():
        value = await fn()
        price = os.getenv("LENS_USD_PER_SEARCH")
        return value, {
            "cost_usd": 0 if op == "upload" else (float(price) if price else None)
        }

    result, _ = await st.tracked(sid, rid, op, "SerpApi", "google_lens", step)
    return result


@api.post("/shopping/scan")
async def scan(
    file: UploadFile = File(...),
    session_id: str = Form("main", pattern="^[a-zA-Z0-9_-]{1,80}$"),
    request_id: str = Form("", pattern="^[a-zA-Z0-9_-]{0,80}$"),
    allow_cloud: bool = Form(False),
    lens: bool = Form(False),
):
    if not allow_cloud:
        raise HTTPException(
            422, "Use only a reviewed public product crop. Set allow_cloud=true."
        )
    if not os.getenv("GROQ_API_KEY"):
        raise HTTPException(
            503, "No vision provider configured. Enter product details manually."
        )
    rid = request_id or st.uid()
    data = await asyncio.to_thread(jpeg, await file.read())

    # Separate ledger entries for both Lens requests. Do not hold any public media URL.
    async def lookup():
        ref = await lens_step(
            session_id, rid, "upload", lambda: shopping.upload_image(data)
        )
        return await lens_step(
            session_id, rid, "search", lambda: shopping.lens_uploaded(ref)
        )

    lens_on = lens and bool(os.getenv("SERPAPI_API_KEY"))
    vision = st.tracked(
        session_id,
        rid,
        "product_ocr",
        "groq",
        os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b"),
        lambda: providers.read_product(data),
    )
    results = await asyncio.gather(
        vision, *([lookup()] if lens_on else []), return_exceptions=True
    )
    if isinstance(results[0], Exception):
        raise results[0]
    product, meta = results[0]
    warnings = []
    if lens and not lens_on:
        warnings.append("Lens is not configured. No live price lookup was performed.")
    if lens_on and isinstance(results[1], Exception):
        warnings.append("Lens failed. Check prices manually.")
    use_live = lens_on and not isinstance(results[1], Exception)
    if not product["title"] and not product["sku"]:
        return ok(
            dict(
                type="clarification",
                message="No clear product. Crop the style code and price or enter them manually.",
                product=product,
                action=None,
                warnings=warnings,
            ),
            request_id=rid,
            **meta,
        )
    offers = results[1] if use_live else catalogue()
    result = report(
        session_id,
        product,
        offers,
        "lens" if use_live else ("catalogue" if offers else "no_listings"),
    )
    result["warnings"] = warnings
    return ok(result, request_id=rid, **meta)


@api.post("/audio/transcribe")
async def transcribe(
    file: UploadFile = File(...),
    session_id: str = Form("main", pattern="^[a-zA-Z0-9_-]{1,80}$"),
    allow_cloud: bool = Form(False),
):
    if not allow_cloud or os.getenv("ENABLE_AUDIO") != "1":
        raise HTTPException(
            403, "Use phone transcription. Uploads disabled by default."
        )
    data = await file.read()
    value, meta = await st.tracked(
        session_id,
        st.uid(),
        "transcribe",
        "groq",
        os.getenv("GROQ_TRANSCRIBE_MODEL", "whisper-large-v3-turbo"),
        lambda: providers.transcribe(data, file.filename or "clip.m4a"),
    )
    return ok({"type": "transcript", "text": value}, **meta)


class Audit(Base):
    cloud: bool = False
    memory_ids: list[ID] = Field(default_factory=list, max_length=40)


@api.post("/audit")
async def audit(x: Audit):
    sid = x.session_id
    records = [
        r
        for r in st.memories(sid)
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
            for e in st.history(sid)
            if e["ref"] in x.memory_ids
        ]
        if len(keep) > 1:
            pairs, meta = await st.tracked(
                sid,
                x.request_id,
                "audit",
                "groq",
                os.getenv("GROQ_AUDIT_MODEL", "openai/gpt-oss-120b"),
                lambda: providers.audit(keep, events),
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
    proposals = st.review(sid, records, pairs)
    return ok(dict(proposals=proposals, examined=len(records)), **meta)


@api.get("/audit")
def pending(session_id: ID = "main"):
    with st.db() as c:
        return ok(
            [
                dict(id=r["id"], **json.loads(r["body"]))
                for r in c.execute(
                    "SELECT * FROM reviews WHERE session=? AND state='pending'",
                    (session_id,),
                )
            ]
        )


class Resolution(Base):
    accept: bool


@api.post("/audit/{review_id}")
def resolve(review_id: ID, x: Resolution):
    return ok(st.resolve(x.session_id, review_id, x.accept))


async def nightly():
    # Local duplicate check once after 02:00 IST. An optional explicit allowlist enables cloud review.
    while True:
        now = st.clock()
        marker = st.folder() / "last-nightly"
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


app.include_router(api)
if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default=8000, type=int)
    args = parser.parse_args()
    load_config()
    if not os.getenv("BUDDY_TOKEN"):
        print("Buddy client token file:", st.folder() / "client.token")
    uvicorn.run(
        app, host="127.0.0.1", port=args.port, access_log=False, log_level="warning"
    )
