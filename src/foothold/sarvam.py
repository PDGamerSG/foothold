"""Sarvam AI for meetings and spoken answers: speech-to-text, translation and text-to-speech.

Standard library only. The key comes from SARVAM_API_KEY and is sent in the
`api-subscription-key` header; it never appears in an error message. Responses are untrusted
data: only the documented fields are read.

Docs: https://docs.sarvam.ai/api-reference-docs/speech-to-text/transcribe, /translate,
/text-to-speech.
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.request
import uuid
from typing import Any

BASE = "https://api.sarvam.ai"
STT_MODEL = os.environ.get("SARVAM_STT_MODEL", "saaras:v4")
STT_MODE = "codemix"  # Hinglish keeps identifiers such as gha-preview in English
TRANSLATE_MODEL = "mayura:v1"
TRANSLATE_LIMIT = 1000
TTS_MODEL = os.environ.get("SARVAM_TTS_MODEL", "bulbul:v3")
TTS_SPEAKER = os.environ.get("SARVAM_TTS_SPEAKER", "shubh")
TTS_LIMIT = 2500
TIMEOUT = 60.0
RETRY = frozenset({429, 500, 502, 503, 504})

LANGUAGES: dict[str, str] = {
    "en-IN": "English",
    "hi-IN": "हिन्दी (Hindi)",
    "bn-IN": "বাংলা (Bengali)",
    "ta-IN": "தமிழ் (Tamil)",
    "te-IN": "తెలుగు (Telugu)",
    "kn-IN": "ಕನ್ನಡ (Kannada)",
    "ml-IN": "മലയാളം (Malayalam)",
    "mr-IN": "मराठी (Marathi)",
    "gu-IN": "ગુજરાતી (Gujarati)",
    "pa-IN": "ਪੰਜਾਬੀ (Punjabi)",
    "od-IN": "ଓଡ଼ିଆ (Odia)",
}
_SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")


class SarvamError(RuntimeError):
    """A Sarvam request failed. code is unavailable, upstream or bad_response."""

    def __init__(self, code: str, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.code, self.status = code, status


def api_key() -> str | None:
    return os.environ.get("SARVAM_API_KEY") or None


def _message(raw: bytes) -> str:
    try:
        body = json.loads(raw)
    except ValueError:
        return ""
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict):
        return str(err.get("message") or err.get("code") or "")[:200]
    return str((body or {}).get("detail") or "")[:200] if isinstance(body, dict) else ""


def _post(path: str, *, key: str, body: bytes, content_type: str, retries: int = 2) -> dict:
    req = urllib.request.Request(
        f"{BASE}/{path}",
        data=body,
        headers={"api-subscription-key": key, "Content-Type": content_type},
        method="POST",
    )
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
                out = json.loads(res.read())
            if not isinstance(out, dict):
                raise SarvamError("bad_response", f"Sarvam {path} did not answer with an object")
            return out
        except urllib.error.HTTPError as exc:
            if exc.code in RETRY and attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            detail = _message(exc.read())
            raise SarvamError(
                "upstream",
                f"Sarvam {path} answered {exc.code}" + (f": {detail}" if detail else ""),
                exc.code,
            ) from None
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise SarvamError(
                "upstream", f"Sarvam is not reachable ({type(exc).__name__})"
            ) from None
        except json.JSONDecodeError:
            raise SarvamError("bad_response", f"Sarvam {path} did not answer with JSON") from None
    raise SarvamError("upstream", "Sarvam did not answer")  # pragma: no cover


def _need_key(key: str | None) -> str:
    key = key or api_key()
    if not key:
        raise SarvamError("unavailable", "no Sarvam credentials (set SARVAM_API_KEY)")
    return key


def _chunks(text: str, limit: int) -> list[str]:
    """Text cut at sentence ends into pieces of at most limit characters."""
    out, cur = [], ""
    for sentence in _SENTENCE_END.split(text.strip()):
        while len(sentence) > limit:
            out.append(sentence[:limit])
            sentence = sentence[limit:]
        if cur and len(cur) + 1 + len(sentence) > limit:
            out.append(cur)
            cur = sentence
        else:
            cur = f"{cur} {sentence}".strip()
    if cur:
        out.append(cur)
    return out


def translate(text: str, target: str, *, source: str = "en-IN", key: str | None = None) -> str:
    key = _need_key(key)
    parts = []
    for piece in _chunks(text, TRANSLATE_LIMIT):
        body = {
            "input": piece,
            "source_language_code": source,
            "target_language_code": target,
            "model": TRANSLATE_MODEL,
            "mode": "code-mixed",
        }
        res = _post(
            "translate", key=key, body=json.dumps(body).encode(), content_type="application/json"
        )
        out = res.get("translated_text")
        if not isinstance(out, str):
            raise SarvamError("bad_response", "translate answer has no translated_text")
        parts.append(out.strip())
    return " ".join(p for p in parts if p)


def text_to_speech(
    text: str, language: str, *, key: str | None = None, speaker: str | None = None
) -> bytes:
    """MP3 audio of text read in language, by speaker (a lowercase Bulbul voice name)."""
    key = _need_key(key)
    body = {
        "text": text[:TTS_LIMIT],
        "language_code": language,
        "model": TTS_MODEL,
        "speaker": speaker or TTS_SPEAKER,
        "output_audio_codec": "mp3",
    }
    res = _post(
        "text-to-speech", key=key, body=json.dumps(body).encode(), content_type="application/json"
    )
    audios = res.get("audios")
    if not isinstance(audios, list) or not audios or not all(isinstance(a, str) for a in audios):
        raise SarvamError("bad_response", "text-to-speech answer has no audio")
    return b"".join(base64.b64decode(a) for a in audios)


def speech_to_text(audio: bytes, filename: str, *, key: str | None = None) -> dict[str, Any]:
    """Transcribe one clip of at most 30 seconds: {"transcript", "language_code", "chunks":
    [{"text", "start", "end"}]}. Longer recordings are cut into windows by the caller."""
    key = _need_key(key)
    boundary = uuid.uuid4().hex
    fields = {"model": STT_MODEL, "mode": STT_MODE, "timestamp_granularity": "segment"}
    mime = "audio/wav" if filename.lower().endswith(".wav") else "audio/mpeg"
    parts = []
    for name, value in fields.items():
        head = f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
        parts.append(f"{head}{value}\r\n".encode())
    parts.append(
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
            f'filename="{os.path.basename(filename)}"\r\nContent-Type: {mime}\r\n\r\n'
        ).encode()
        + audio
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    res = _post(
        "speech-to-text",
        key=key,
        body=b"".join(parts),
        content_type=f"multipart/form-data; boundary={boundary}",
    )
    segments = res.get("segments") if isinstance(res.get("segments"), list) else []
    chunks = [
        {
            "text": str(s.get("text") or "").strip(),
            "start": float(s.get("start") or 0.0),
            "end": float(s.get("end") or 0.0),
        }
        for s in segments
        if isinstance(s, dict) and str(s.get("text") or "").strip()
    ]
    return {
        "transcript": str(res.get("transcript") or "").strip(),
        "language_code": res.get("language_code"),
        "chunks": chunks,
    }


SPEAK_MAX = 2400
_MARKUP = re.compile(r"[`*_#>|]+")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")


def speakable(text: str) -> str:
    """Text without Markdown links or emphasis, cut at a sentence end to SPEAK_MAX characters."""
    value = _MARKUP.sub("", _LINK.sub(r"\1", text))
    value = re.sub(r"\s+", " ", value).strip()
    if len(value) <= SPEAK_MAX:
        return value
    cut = value[:SPEAK_MAX]
    end = max(cut.rfind(". "), cut.rfind("। "), cut.rfind("? "))
    return cut[: end + 1] if end > SPEAK_MAX // 2 else cut


def speak(text: str, language: str, *, key: str | None = None) -> dict[str, str]:
    """Translate English text into language (unless English) and read it aloud. The audio is
    returned, never stored."""
    if language not in LANGUAGES:
        raise ValueError(f"language must be one of {', '.join(LANGUAGES)}")
    clean = speakable(text)
    if not clean:
        raise ValueError("there is no text to read aloud")
    spoken = clean if language == "en-IN" else translate(clean, language, key=key)
    audio = text_to_speech(spoken, language, key=key)
    return {
        "language": language,
        "text": spoken,
        "mime": "audio/mpeg",
        "audio": base64.b64encode(audio).decode("ascii"),
    }
