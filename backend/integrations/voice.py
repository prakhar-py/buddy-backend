"""Check for speech on a separate copy. Keep the original upload intact."""

import subprocess

import imageio_ffmpeg
import webrtcvad

SAMPLE_RATE = 16000
FRAME_BYTES = SAMPLE_RATE * 2 * 20 // 1000  # 20 ms of mono signed 16-bit audio
MAX_SECONDS = 30


def quiet_clip(audio: bytes) -> bool:
    """Reject only short, successfully decoded M4A and WAV clips without speech."""
    if audio[4:8] == b"ftyp":
        container = "mov"
    elif audio[:4] == b"RIFF" and audio[8:12] == b"WAVE":
        container = "wav"
    else:
        return False
    try:
        # No files or URLs from the upload. Bound decoding time and output size.
        # fmt: off
        decoded = subprocess.run(
            [
                imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-v", "error",
                "-protocol_whitelist", "pipe", "-threads", "1",
                "-f", container, "-i", "pipe:0", "-map", "0:a:0",
                "-t", str(MAX_SECONDS + 1), "-ac", "1", "-ar", str(SAMPLE_RATE),
                "-f", "s16le", "pipe:1",
            ],
            input=audio, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=3, check=True,
        ).stdout
        # fmt: on
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return False
    if not decoded or len(decoded) > MAX_SECONDS * SAMPLE_RATE * 2:
        return False
    detector = webrtcvad.Vad(2)
    voiced = 0
    for offset in range(0, len(decoded) - FRAME_BYTES + 1, FRAME_BYTES):
        if detector.is_speech(decoded[offset : offset + FRAME_BYTES], SAMPLE_RATE):
            voiced += 1
            if voiced >= 5:  # Keep brief replies such as yes or haan.
                return False
    return True
