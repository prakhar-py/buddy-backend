"""Drop whole non-speech events. Never rewrite a transcript into a command."""

import re

# Keep the offline mirror in phone/buddy.js aligned via tests/speech_cases.json.
_WORDS = re.compile(r"[a-z0-9\u0900-\u0963\u0966-\u097f]+")
_FILLER = re.compile(
    r"h*m+|m+h+|u+h+|u+m+|e+r+m*|a+h+|h+u+h+|sh+|"
    r"n+o+i+[sc]+e+s*|silence|static|inaudible|unintelligible|"
    r"humming|buzzing|coughing|breathing|applause|laughter|"
    r"ह+म+(?:्म*)+|म{2,}|उम्+|शोर|खामोशी"
)
_LABEL = re.compile(
    r"(?:background|ambient|white|wind|traffic|mic|microphone|loud) "
    r"(?:n+o+i+[sc]+e+s*|music|sounds?|static)|no speech(?: detected)?|"
    r"music playing|music|blank audio|बैकग्राउंड शोर"
)
_LOOP = re.compile(r"([a-z\u0904-\u0939]{1,3})\1{4,}")
_MARKER = re.compile(
    r"[\[(](?:background )?(?:noise|music|inaudible|silence|humming)[\])]", re.I
)


def is_noise(text: str) -> bool:
    words = _WORDS.findall(text.lower())
    if len(words) > 2:
        words = [w for w in words if w not in {"and", "aur", "और"}] or words
    if _LABEL.fullmatch(" ".join(words)):
        return True
    if len(words) >= 5 and len(set(words)) == 1:
        return True
    return all(_LOOP.fullmatch(w) or _FILLER.fullmatch(w) for w in words)


def skip_playback(text: str) -> bool:
    return is_noise(text) or bool(_LOOP.search(text.lower()) or _MARKER.search(text))


def no_speech(segments) -> bool:
    """Use optional Whisper scores only when all segments are weak and likely silent."""

    def weak(segment):
        if not isinstance(segment, dict):
            return False
        probability = segment.get("no_speech_prob")
        confidence = segment.get("avg_logprob")
        return (
            type(probability) in (int, float)
            and probability >= 0.8
            and type(confidence) in (int, float)
            and confidence <= -1.0
        )

    return isinstance(segments, list) and bool(segments) and all(map(weak, segments))


def ignored():
    return {
        "type": "ignored",
        "ignored": True,
        "speak": False,
        "text": "",
        "message": "",
        "actions": [],
    }
