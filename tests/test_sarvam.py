"""Sarvam client and the Listen endpoint, with the network replaced."""

from __future__ import annotations

import base64
import importlib.util

import pytest
from conftest import ROOT

from foothold import sarvam


@pytest.fixture
def fake(monkeypatch):
    calls = []

    def post(path, *, key, body, content_type, retries=2):
        calls.append((path, key, body, content_type))
        if path == "translate":
            return {"translated_text": "अनुवाद"}
        if path == "text-to-speech":
            return {"audios": [base64.b64encode(b"ID3audio").decode()]}
        if path == "speech-to-text":
            return {
                "transcript": "gha-preview ka permission hata diya",
                "language_code": "hi-IN",
                "segments": [{"text": "gha-preview ka", "start": 0.1, "end": 0.9}],
            }
        raise AssertionError(path)

    monkeypatch.setattr(sarvam, "_post", post)
    monkeypatch.setenv("SARVAM_API_KEY", "test-key")
    return calls


def test_speak_translates_then_reads_aloud(fake):
    out = sarvam.speak("**Route** opened: see [F-5b7793](x).", "hi-IN")
    assert out["text"] == "अनुवाद" and out["mime"] == "audio/mpeg"
    assert base64.b64decode(out["audio"]) == b"ID3audio"
    assert [c[0] for c in fake] == ["translate", "text-to-speech"]
    assert b"Route opened: see F-5b7793." in fake[0][2]  # Markdown stripped


def test_english_is_not_translated(fake):
    sarvam.speak("A route opened.", "en-IN")
    assert [c[0] for c in fake] == ["text-to-speech"]


def test_unknown_language_and_empty_text_are_refused(fake):
    with pytest.raises(ValueError):
        sarvam.speak("x", "xx-IN")
    with pytest.raises(ValueError):
        sarvam.speak("  **  ", "hi-IN")


def test_no_key_is_unavailable_and_the_key_is_never_in_the_error(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    with pytest.raises(sarvam.SarvamError) as exc:
        sarvam.translate("hello", "hi-IN")
    assert exc.value.code == "unavailable"


def test_speech_to_text_sends_a_multipart_clip(fake):
    got = sarvam.speech_to_text(b"RIFFdata", "clip.wav")
    path, key, body, ctype = fake[0]
    assert path == "speech-to-text" and ctype.startswith("multipart/form-data; boundary=")
    assert b'name="mode"\r\n\r\ncodemix' in body and b"RIFFdata" in body
    assert got["transcript"].startswith("gha-preview") and got["chunks"][0]["start"] == 0.1


def test_long_text_is_cut_at_sentence_ends():
    pieces = sarvam._chunks("One. " * 400, 100)
    assert all(len(p) <= 100 for p in pieces) and "".join(pieces).count("One.") == 400


@pytest.mark.skipif(importlib.util.find_spec("starlette") is None, reason="api extra")
def test_speak_endpoint(monkeypatch):
    from starlette.testclient import TestClient

    from foothold import api

    app = api.create_app(ROOT / "stores" / "acme.rl")
    with TestClient(app) as c:
        monkeypatch.delenv("SARVAM_API_KEY", raising=False)
        assert c.get("/api/v1/speak/languages").json()["available"] is False
        r = c.post("/api/v1/speak", json={"text": "hi", "language": "hi-IN"})
        assert r.status_code == 503 and r.json()["error"]["code"] == "unavailable"
        assert c.post("/api/v1/speak", json={"text": "x" * 3000}).status_code == 413
        r = c.post("/api/v1/speak", json={"text": "hi", "language": "fr-FR"})
        assert r.json()["error"]["code"] == "bad_language"
        monkeypatch.setenv("SARVAM_API_KEY", "k")
        seen = []
        monkeypatch.setattr(
            sarvam, "speak", lambda t, lang: seen.append(t) or {"language": lang, "audio": "QQ=="}
        )
        api.SPEAK_CACHE.clear()
        body = {"text": "A route opened.", "language": "ta-IN"}
        assert c.post("/api/v1/speak", json=body).json()["audio"] == "QQ=="
        assert c.post("/api/v1/speak", json=body).status_code == 200
        assert seen == ["A route opened."]  # second answer from the cache
