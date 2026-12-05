import json

from conftest import ROOT

from foothold.cli import main
from foothold.store import open_store

STORE = ROOT / "stores" / "acme.rl"
PUBLISH = ["fleet", "publish", str(STORE), "--project", "acme-demo", "--revision", "demo-v1"]


def test_dry_run_emits_only_aliases_and_counts(capsys, monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)
    before = STORE.read_bytes()
    assert main([*PUBLISH, "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "project": "acme-demo",
        "revision": "demo-v1",
        "reachable_findings": 10,
        "unknown_findings": 0,
        "findings_with_accepted_fixes": 10,
        "passing_flows": 7,
        "unknown_flows": 0,
        "broken_flows": 0,
    }
    assert STORE.read_bytes() == before


def test_publish_requires_connection_settings(capsys, monkeypatch):
    for name in ("NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    assert main(PUBLISH) == 2
    result = capsys.readouterr()
    assert not result.out
    assert "NEO4J_URI, NEO4J_USERNAME, NEO4J_PASSWORD" in result.err


def test_rejects_a_database_without_a_scan(tmp_path, capsys):
    empty = tmp_path / "empty.rl"
    with open_store(empty):
        pass
    args = ["fleet", "publish", str(empty), *PUBLISH[3:], "--dry-run"]
    assert main(args) == 2
    result = capsys.readouterr()
    assert not result.out
    assert "no Foothold scan" in result.err
