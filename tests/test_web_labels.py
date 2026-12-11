"""Every check `foothold repo` can report has a label in the web app's risk queue and an
explanation in its briefing, so a new check never shows up there as a bare ID."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ("repo_scan.py", "workflow_rules.py", "pivots.py", "scouts/agents.py")


def _check_ids() -> set[str]:
    ids: set[str] = set()
    for name in SOURCES:
        text = (ROOT / "src" / "foothold" / name).read_text()
        ids |= set(re.findall(r'Check\(\s*"([a-z0-9-]+)"', text))
        ids |= set(re.findall(r'\b(?:Hit|hit|_hit)\(\s*"([a-z0-9-]+)"', text))
        ids |= set(re.findall(r'\bid="([a-z0-9-]+)"', text))
    return ids


def _keys(path: str, table: str) -> set[str]:
    text = (ROOT / path).read_text()
    body = text[text.index(f"export const {table}") :]
    body = body[: body.index("\n};")]
    return set(re.findall(r'^\s*"([a-z0-9-]+)":', body, re.M))


def test_every_repository_check_has_web_text() -> None:
    ids = _check_ids()
    assert len(ids) > 20
    assert ids <= _keys("web/src/lib/queue.ts", "CHECK_LABEL")
    assert ids <= _keys("web/src/pages/briefing/repos.ts", "WARNING_WHY")
