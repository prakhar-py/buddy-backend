"""Read text on the server using Apple Vision on macOS or Tesseract on Linux."""

import asyncio
import hashlib
import os
import sys
import tempfile
from pathlib import Path

from backend.config import folder


class OCRError(Exception):
    """Display-safe OCR error."""


_LOCK = asyncio.Lock()
_HOME = Path(__file__).resolve().parent
_SOURCE = _HOME / "OCR.swift"


async def _run(*args, data=b"", timeout):
    # No shell, file input, provider credentials or diagnostic logs.
    env = {k: os.environ[k] for k in ("HOME", "TMPDIR", "LANG") if k in os.environ}
    env.update(PATH="/usr/bin:/bin", OMP_THREAD_LIMIT="2")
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
        raise OCRError("OCR timed out. Try a smaller image.") from None
    return proc.returncode, output


def engine() -> str:
    if sys.platform == "linux":
        return "tesseract"
    if sys.platform == "darwin":
        return "mac_vision"
    raise OCRError("OCR requires Linux or macOS.")


async def command():
    if engine() == "tesseract":
        return ("/usr/bin/tesseract", "stdin", "stdout", "-l", "eng+hin", "--psm", "6")
    return (await _binary(),)


async def _binary():
    root = folder()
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
            status, result = await _run(*await command(), data=image, timeout=20)
    except OSError:
        raise OCRError("OCR unavailable. Check the OCR installation.") from None
    if status:
        raise OCRError("Could not read this image. Try a clearer crop.")
    return result.decode("utf-8").strip()[:8000]


async def prepare():
    if engine() == "tesseract":
        status, result = await _run("/usr/bin/tesseract", "--list-langs", timeout=10)
        if status or not {b"eng", b"hin"}.issubset(result.splitlines()):
            raise OCRError("Install Tesseract and its English and Hindi language data.")
    else:
        await _binary()


if __name__ == "__main__":
    try:
        asyncio.run(prepare())
        print(f"OCR ready ({engine()}).")
    except (OCRError, OSError) as exc:
        raise SystemExit(str(exc)) from None
