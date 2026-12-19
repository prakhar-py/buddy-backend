import re
from typing import Annotated, Literal

from fastapi import (
    HTTPException,
)
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from backend.storage import database

ID = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,80}$")]
Lang = Literal["en", "hi", "hinglish"]
TIME = r"^(?:[01]\d|2[0-3]):[0-5]\d$"
SECRET = re.compile(
    r"(?i)(?<!\w)(?:p[.\s-]*i[.\s-]*n|o[.\s-]*t[.\s-]*p|pass\s*(?:word|code)|cvv|secret code|bank code|one.time (?:code|password)|access token)(?!\w)|पिन|ओटीपी|पासवर्ड|gsk_|(?:\d[\s-]?){10}"
)


def guard(*parts):
    if SECRET.search(" ".join(str(p) for p in parts)):
        raise HTTPException(422, "Handle private facts on the phone only.")


def ok(data, **meta):
    return {"success": True, "data": data, "meta": meta}


class Base(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    session_id: ID = "main"
    request_id: ID = Field(default_factory=database.uid)
