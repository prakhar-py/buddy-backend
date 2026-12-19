"""Optional macOS Vision OCR. Run python3 ocr.py to compile before first use."""

import asyncio
import hashlib
import os
from pathlib import Path
import sys
import tempfile


class OCRError(Exception):
    """Display-safe OCR error."""


OCROrror = OCRError
_LOCK = asyncio.Lock()
_HOME = Path(__file__).resolve().parent
_SOURCE = _HOME / "OCR.swift"


async def _run(*args, data=b"", timeout):
    # No shell, file input, provider credentials or diagnostic logs.
    env = {k: os.environ[k] for k in ("HOME", "TMPDIR", "LANG") if k in os.environ}
    env["PATH"] = "/usr/bin:/bin"
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env=env,
    )
    try:
        output, _ = await asyncio.wait_for(proc.communicate(data), timeout)
    except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        await proc.wait()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise OCRError(
            "Mac OCR timed out. Try a smaller image or precompile with python3 ocr.py."
        ) from None
    return proc.returncode, output


async def _binary():
    if sys.platform != "darwin":
        raise OCRError("Local OCR requires macOS and Apple Command Line Tools.")
    root = (
        Path(os.getenv("BUDDY_DATA_DIR") or (_HOME / ".runtime")).expanduser().resolve()
    )
    directory = root / "ocr"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (
        directory.is_symlink()
        or directory.stat().st_uid != os.getuid()
        or directory.stat().st_mode & 0o077
    ):
        raise OCRError("Use a private OCR cache directory.")
    version = hashlib.sha256(_SOURCE.read_bytes()).hexdigest()[:16]
    target = directory / ("vision-" + version)
    if not target.is_file():
        with tempfile.TemporaryDirectory(dir=directory) as temp:
            stage = Path(temp) / "vision"
            status, _ = await _run(
                "/usr/bin/swiftc",
                "-module-cache-path",
                directory / "modules",
                _SOURCE,
                "-o",
                stage,
                timeout=90,
            )
            if status:
                raise OCRError(
                    "Cannot build local OCR. Check Apple Command Line Tools and OCR.swift."
                )
            stage.chmod(0o700)
            stage.replace(target)
    return target


async def read_text(image: bytes) -> str:
    """Extract up to 8,000 characters. The caller decides what data, if any, to keep."""
    if not isinstance(image, bytes) or not 0 < len(image) <= 6_000_000:
        raise OCRError("Supply a JPEG or PNG up to 6 MB.")
    try:
        async with _LOCK:
            executable = await _binary()
            status, result = await _run(executable, data=image, timeout=20)
    except OSError:
        raise OCRError(
            "Mac OCR unavailable. Check the compiler and private cache directory."
        ) from None
    if status == 2:
        raise OCRError(
            "Invalid or oversized image. Supply a JPEG or PNG up to 50 megapixels."
        )
    if status:
        raise OCRError("Vision could not read this image. Try a clearer crop.")
    return result.decode("utf-8").strip()


if __name__ == "__main__":
    try:
        asyncio.run(_binary())
        print("Mac OCR helper ready.")
    except (OCRError, OSError) as exc:
        raise SystemExit(str(exc)) from None
