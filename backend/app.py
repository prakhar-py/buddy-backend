"""FastAPI startup, authentication and shared error handling."""

import asyncio
import os
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend import config
from backend.api import assistant, audit, media
from backend.api import memory as memory_api
from backend.api import shopping as shopping_api
from backend.api.documentation import BuddyAPI
from backend.integrations import groq, shopping, shortcuts, tts, weather
from backend.storage import database


@asynccontextmanager
async def lifespan(app):
    app.state.token = config.load_config()
    app.state.limiter = deque()
    database.init()
    if tts.enabled():
        try:
            await tts.synthesize("Shopping mode is on.", "en", "warm")
        except Exception:
            # An optional voice pack must not bring down chat.
            import logging

            logging.getLogger("uvicorn.error").warning(
                "Could not warm the speech model."
            )
    task = (
        asyncio.create_task(audit.nightly()) if os.getenv("NIGHTLY_SESSION") else None
    )
    try:
        yield
    finally:
        if task:
            task.cancel()


PUBLIC_DEMO = os.getenv("BUDDY_PUBLIC_DEMO") == "1"
app = BuddyAPI(
    title="Buddy assistant",
    version="1.0.0",
    lifespan=lifespan,
    description=(
        "Public demo. No token required. "
        if PUBLIC_DEMO
        else "Authorize with the Buddy client token. "
    )
    + "Start with GET /api/v1/capabilities. Use a fresh session_id for each conversation. "
    "For Expo, pass only the HTTPS origin to connectBuddy. The bridge adds /api/v1.",
)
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


def rate_limit(request: Request):
    if request.method == "POST":
        q = app.state.limiter
        t = time.monotonic()
        while q and t - q[0] > 60:
            q.popleft()
        if len(q) >= 90:
            raise HTTPException(429, "Please wait before retrying.")
        q.append(t)


dependencies = [] if PUBLIC_DEMO else [Depends(auth)]
api = APIRouter(prefix="/api/v1", dependencies=[*dependencies, Depends(rate_limit)])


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


@app.exception_handler(shortcuts.ActionError)
async def action_error(request, e):
    return JSONResponse({"success": False, "error": str(e)}, 422)


@app.exception_handler(groq.ProviderError)
@app.exception_handler(weather.WeatherError)
@app.exception_handler(shopping.ShoppingError)
async def upstream_error(request, e):
    return JSONResponse({"success": False, "error": str(e)}, 502)


@app.get("/health")
def health():
    return {"ok": True, "version": "1.0"}


for module in (assistant, memory_api, media, shopping_api, audit):
    api.include_router(module.router)
app.include_router(api)
