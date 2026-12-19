"""One resident Supertonic model. Synthesis stays on the API host."""

import asyncio
import io
import os
import re
import threading
from functools import lru_cache
from pathlib import Path

from backend import inr

MODEL = "supertonic-3"
VOICES = {"warm": "F3", "deep": "M2"}
_EN = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split()
_HI = (
    "शून्य एक दो तीन चार पाँच छह सात आठ नौ "
    "दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस "
    "बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस "
    "तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस "
    "चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास "
    "पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ "
    "साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर "
    "सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्नासी "
    "अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी "
    "नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे"
).split()
_ROMAN = dict(
    zip(
        "haan nahi nahin hai hain ho kya ka ki ke ko aur aap aapka aapki aapke apni hum main mein se ne par pe liye yeh ye woh wo yaad kal aaj agle hafte jaana jana rahe rahi chahiye dikhaun dikhaoon doon bataun sasta sasti kitne kitna rupaye rupay goa".split(),
        "हाँ नहीं नहीं है हैं हो क्या का की के को और आप आपका आपकी आपके अपनी हम मैं में से ने पर पे लिए ये ये वो वो याद कल आज अगले हफ़्ते जाना जाना रहे रही चाहिए दिखाऊँ दिखाऊँ दूँ बताऊँ सस्ता सस्ती कितने कितना रुपये रुपये गोवा".split(),
        strict=True,
    )
)


def number(n, hi):
    for divisor, en, hindi in (
        (10000000, "crore", "करोड़"),
        (100000, "lakh", "लाख"),
        (1000, "thousand", "हज़ार"),
        (100, "hundred", "सौ"),
    ):
        if n >= divisor:
            q, r = divmod(n, divisor)
            return (
                number(q, hi)
                + " "
                + (hindi if hi else en)
                + (" " + number(r, hi) if r else "")
            )
    if hi:
        return _HI[n]
    if n < 20:
        return _EN[n]
    return _TENS[n // 10] + (" " + _EN[n % 10] if n % 10 else "")


def spoken(text: str, language: str):
    hi = language != "en" or bool(re.search(r"[ऀ-ॿ]", text))

    def money(m):
        paise = inr.parse_price(m.group())
        if not paise:
            return m.group()
        whole, fraction = divmod(paise, 100)
        unit = (
            (" रुपया" if whole == 1 else " रुपये")
            if hi
            else (" rupee" if whole == 1 else " rupees")
        )
        result = number(whole, hi) + unit
        if fraction:
            result += (
                (" और " if hi else " and ")
                + number(fraction, hi)
                + (" पैसे" if hi else " paise")
            )
        return result

    text = inr._TAGGED.sub(money, text)
    if language == "hinglish":
        text = re.sub(
            r"[a-zA-Z]+", lambda m: _ROMAN.get(m.group().lower(), m.group()), text
        )
    text = re.sub(r"[*_`#]+", "", text).strip()
    return text, "hi" if hi else "en"


def model_dir():
    return os.getenv("BUDDY_TTS_DIR", "").strip()


def enabled():
    directory = model_dir()
    return bool(directory and (Path(directory) / "onnx/vocoder.onnx").is_file())


@lru_cache(maxsize=1)
def engine():
    from supertonic import TTS

    return TTS(
        model_dir=model_dir(),
        auto_download=False,
        intra_op_num_threads=2,
        inter_op_num_threads=1,
    )


@lru_cache(maxsize=96)
def _encode(text, lang, voice):
    import numpy as np
    import soundfile as sf

    model = engine()
    wav, _ = model.synthesize(
        text,
        model.get_voice_style(VOICES[voice]),
        lang=lang,
        total_steps=4,
        speed=1.08,
        max_chunk_length=145,
        silence_duration=0.16,
    )
    samples = wav.flatten()
    audible = np.flatnonzero(np.abs(samples) > 0.004)
    if not len(audible):
        raise ValueError("Empty speech")
    # Shorten initial silence, leave a small lead-in before the first consonant.
    start = max(0, int(audible[0]) - model.sample_rate // 25)
    out = io.BytesIO()
    sf.write(out, samples[start:], model.sample_rate, format="MP3")
    return out.getvalue()


_lock = threading.Lock()


def _speak(text, lang, voice):
    # The lock stays held during inference even when a phone cancels playback.
    if not _lock.acquire(timeout=2):
        raise TimeoutError("Voice busy")
    try:
        before = _encode.cache_info().hits
        audio = _encode(text, lang, voice)
        return audio, {"cached": _encode.cache_info().hits > before, "cost_usd": 0}
    finally:
        _lock.release()


async def synthesize(text, language, voice):
    text, lang = spoken(text, language)
    return await asyncio.to_thread(_speak, text, lang, voice)
