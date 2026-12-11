"""Record the Acme security calls as audio, then transcribe them back, with Sarvam.

    SARVAM_API_KEY=... uv run python scripts/make_meeting_audio.py

The Acme calls are made up, like the rest of the fixture, so there is no real recording. This
script reads each transcript in fixtures/acme/meetings aloud (one Bulbul voice per person,
code-mixed Hindi and English) into web/public/audio/<transcript name>.mp3, and writes each
sentence's clip to a temporary folder. It then runs every clip through Sarvam speech-to-text
(`foothold meetings transcribe` does the same) and reports how close the transcription comes to
the written text, so the speech-to-text path is checked on the same calls. Rerun
scripts/export_site_data.py afterwards so meetings.json links the audio.
"""

from __future__ import annotations

import difflib
import json
import sys
import tempfile
from pathlib import Path

from foothold import sarvam

ROOT = Path(__file__).resolve().parent.parent
MEETINGS = ROOT / "fixtures" / "acme" / "meetings"
AUDIO = ROOT / "web" / "public" / "audio"
VOICES = {"Arjun": "aditya", "Priya": "priya", "Sam": "rohan", "Lena": "kavya"}


def main() -> int:
    if sarvam.api_key() is None:
        print("set SARVAM_API_KEY", file=sys.stderr)
        return 2
    AUDIO.mkdir(parents=True, exist_ok=True)
    report = []
    with tempfile.TemporaryDirectory() as tmp:
        for path in sorted(MEETINGS.glob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            clips = []
            for i, u in enumerate(doc["utterances"]):
                voice = VOICES.get(u["speaker"], sarvam.TTS_SPEAKER)
                audio = sarvam.text_to_speech(u["text"], "hi-IN", speaker=voice)
                clip = Path(tmp) / f"{path.stem}-{i:02}.mp3"
                clip.write_bytes(audio)
                clips.append(audio)
                heard = sarvam.speech_to_text(audio, clip.name)["transcript"]
                ratio = difflib.SequenceMatcher(None, u["text"].lower(), heard.lower()).ratio()
                report.append((path.stem, u["speaker"], round(ratio, 2), u["text"], heard))
            # MP3 frames can be joined end to end; players read the result as one file.
            (AUDIO / f"{path.stem}.mp3").write_bytes(b"".join(clips))
            print(f"wrote web/public/audio/{path.stem}.mp3 ({len(clips)} sentences)")
    for stem, speaker, ratio, _text, heard in report:
        print(f"{ratio:4.2f} {stem} {speaker}: {heard}")
    mean = sum(r[2] for r in report) / len(report)
    print(f"mean similarity of transcription to the written text: {mean:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
