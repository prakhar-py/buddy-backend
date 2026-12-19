import asyncio
import base64
import os
import time
from typing import Literal

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    UploadFile,
)
from fastapi.responses import Response
from pydantic import Field

from backend import images, inr, speech
from backend.api.common import Base, Lang, guard, ok
from backend.integrations import groq, ocr, tts, voice
from backend.storage import database
from backend.storage import usage as ledger

router = APIRouter()


# Camera data never enters the conversation router. OCR has no action or memory capability.
@router.post("/camera/read")
async def read(file: UploadFile = File(...)):
    data = await asyncio.to_thread(images.jpeg, await file.read())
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
        route=ocr.engine(),
    )


@router.post("/audio/transcribe")
async def transcribe(
    language: Lang | None = Form(None),
    file: UploadFile = File(...),
    session_id: str = Form("main", pattern="^[a-zA-Z0-9_-]{1,80}$"),
    allow_cloud: bool = Form(False),
):
    if not allow_cloud or os.getenv("ENABLE_AUDIO") != "1":
        raise HTTPException(
            403, "Use phone transcription. Uploads disabled by default."
        )
    data = await file.read()
    if await asyncio.to_thread(voice.quiet_clip, data):
        return ok(speech.ignored(), route="ignored")
    value, meta = await ledger.tracked(
        session_id,
        database.uid(),
        "transcribe",
        "groq",
        os.getenv("GROQ_TRANSCRIBE_MODEL", "whisper-large-v3-turbo"),
        lambda: groq.transcribe(data, file.filename or "clip.m4a", language),
    )
    if speech.is_noise(value):
        return ok(speech.ignored(), **meta)
    return ok({"type": "transcript", "text": value}, **meta)


class Say(Base):
    text: str = Field(max_length=360)
    language: Lang = "en"
    voice: Literal["warm", "deep"] = "warm"
    response_format: Literal["mp3", "base64"] = "mp3"


@router.post("/tts", include_in_schema=False)
@router.post("/audio/speech")
async def speak(x: Say):
    if speech.skip_playback(x.text):
        if x.response_format == "base64":
            return ok(speech.ignored(), route="ignored")
        return Response(status_code=204)
    guard(x.text)
    if inr.has_unmarked_code(x.text):
        raise HTTPException(422, "Keep numeric codes on the phone.")
    if not tts.enabled():
        raise HTTPException(503, "Speech is unavailable. Use the phone voice.")
    start = time.perf_counter()
    try:
        audio, meta = await ledger.tracked(
            x.session_id,
            x.request_id,
            "speech",
            "buddy-ec2",
            tts.MODEL,
            lambda: tts.synthesize(x.text, x.language, x.voice),
        )
    except Exception as error:
        # Don't expose model errors or reply text in the response.
        raise HTTPException(503, "Speech is busy. Use the phone voice.") from error
    ms = round((time.perf_counter() - start) * 1000)
    if x.response_format == "base64":
        return ok(
            dict(
                type="speech",
                audio_base64=base64.b64encode(audio).decode("ascii"),
                mime_type="audio/mpeg",
                voice=x.voice,
            ),
            **meta,
            latency_ms=ms,
        )
    return Response(
        audio,
        media_type="audio/mpeg",
        headers={
            "Content-Disposition": 'inline; filename="buddy.mp3"',
            "Server-Timing": f"tts;dur={ms}",
            "X-Buddy-Cache": "hit" if meta["cached"] else "miss",
            "X-Buddy-Call": meta["call_id"],
        },
    )


@router.post("/camera/describe")
async def describe(
    file: UploadFile = File(...),
    session_id: str = Form("main", pattern="^[a-zA-Z0-9_-]{1,80}$"),
    language: Lang = Form("en"),
    allow_cloud: bool = Form(False),
):
    if not allow_cloud:
        raise HTTPException(403, "Approve sending this frame to vision first.")
    image = await asyncio.to_thread(images.jpeg, await file.read())
    text, meta = await ledger.tracked(
        session_id,
        database.uid(),
        "describe",
        "groq",
        os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b"),
        lambda: groq.describe_frame(image, language),
    )
    return ok(dict(type="observation", text=text, message=text, actions=[]), **meta)
