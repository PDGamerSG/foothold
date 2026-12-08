"""The Try page's recorded pull requests: patches apply to the fixture, results are well formed."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "web" / "public" / "data" / "scenarios.json"


def _scenarios() -> list[dict]:
    return json.loads(DATA.read_text())["scenarios"]


@pytest.mark.parametrize("scenario", _scenarios(), ids=lambda s: s["id"])
def test_patch_applies_to_the_fixture(scenario: dict, tmp_path: Path) -> None:
    head = tmp_path / "acme"
    shutil.copytree(ROOT / "fixtures" / "acme", head)
    subprocess.run(
        ["git", "apply", "--check", "-p1", "-"],
        input=scenario["patch"].encode(),
        cwd=head,
        check=True,
    )


def test_blocked_matches_regressions_and_broken_flows() -> None:
    for s in _scenarios():
        r = s["result"]
        assert r["blocked"] == bool(r["regressions"] or r["broken_flows"]), s["id"]


def test_the_examples_cover_pass_block_and_broken_flow() -> None:
    by_id = {s["id"]: s["result"] for s in _scenarios()}
    assert not by_id["best-fix"]["blocked"]
    assert by_id["triage-reads-customers"]["opened"]
    assert by_id["drop-passrole"]["broken_flows"] == ["preview-exec-role"]


def test_compact_keeps_the_route_names() -> None:
    spec = importlib.util.spec_from_file_location(
        "export_scenarios", ROOT / "scripts" / "export_scenarios.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    compact = module.compact

    finding = {
        "verdict": "reachable",
        "hops": [
            {"src": {"name": "Any GitHub user"}, "dst": {"name": "build"}},
            {"src": {"name": "build"}, "dst": {"name": "gha-preview"}},
        ],
    }
    out = compact(
        {
            "opened": [{"kind": "opened", "id": "F-1", "base": None, "head": finding}],
            "regressions": ["F-1"],
            "broken_flows": [],
            "unchanged": 3,
        }
    )
    assert out["blocked"] is True
    assert out["opened"][0]["route"] == ["Any GitHub user", "build", "gha-preview"]
