import asyncio
import os

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    UploadFile,
)

from backend import images, speech
from backend.api.common import ok
from backend.integrations import groq, ocr, voice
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
        lambda: groq.transcribe(data, file.filename or "clip.m4a"),
    )
    if speech.is_noise(value):
        return ok(speech.ignored(), **meta)
    return ok({"type": "transcript", "text": value}, **meta)
