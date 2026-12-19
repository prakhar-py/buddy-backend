"""Application settings and the private data directory shared by all entry points."""

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def folder():
    path = Path(os.getenv("BUDDY_DATA_DIR", ROOT / ".runtime")).resolve()
    if os.getenv("BUDDY_PUBLIC_DEMO") == "1":
        path = path / "public-demo"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def load_config():
    load_dotenv(ROOT / ".env")
    p = folder()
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
