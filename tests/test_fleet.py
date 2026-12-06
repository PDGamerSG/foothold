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


SNAPSHOTS = [
    {
        "project": "acme-demo",
        "revision": "b2",
        "reachable_findings": 10,
        "unknown_findings": 0,
        "findings_with_accepted_fixes": 10,
        "passing_flows": 7,
        "unknown_flows": 0,
        "broken_flows": 0,
        "published_at": "2026-12-06T10:00:00Z",
    },
    {
        "project": "acme-demo",
        "revision": "a1",
        "reachable_findings": 6,
        "unknown_findings": 1,
        "findings_with_accepted_fixes": 4,
        "passing_flows": 7,
        "unknown_flows": 0,
        "broken_flows": 1,
        "published_at": "2026-12-05T10:00:00Z",
    },
    {"project": "<script>", "revision": "x", "published_at": "2026-12-04T00:00:00Z"},
]


def test_fleet_page_renders_offline_and_escapes(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("NEO4J_URI", raising=False)
    src = tmp_path / "snapshots.json"
    src.write_text(json.dumps(SNAPSHOTS))
    out = tmp_path / "fleet.html"
    assert main(["fleet", "page", "--from", str(src), "-o", str(out)]) == 0
    html = out.read_text()
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert html.index("<code>b2</code>") < html.index("<code>a1</code>")  # newest first
    assert "<polyline" in html  # two revisions draw a trend
    assert "2 published" in html


def test_fleet_page_filters_by_project(tmp_path):
    src = tmp_path / "snapshots.json"
    src.write_text(json.dumps(SNAPSHOTS))
    out = tmp_path / "fleet.html"
    assert (
        main(["fleet", "page", "--from", str(src), "--project", "acme-demo", "-o", str(out)]) == 0
    )
    assert "&lt;script&gt;" not in out.read_text()


def test_fleet_page_without_snapshots_says_so(tmp_path):
    src = tmp_path / "snapshots.json"
    src.write_text("[]")
    out = tmp_path / "fleet.html"
    assert main(["fleet", "page", "--from", str(src), "-o", str(out)]) == 0
    assert "No scan summaries have been published yet" in out.read_text()


def test_neo4j_errors_show_only_the_status_code(monkeypatch):
    import pytest

    neo4j = pytest.importorskip("neo4j")
    from neo4j.exceptions import AuthError

    from foothold import fleet

    for name, value in (
        ("NEO4J_URI", "neo4j://x"),
        ("NEO4J_USERNAME", "u"),
        ("NEO4J_PASSWORD", "s3cret"),
    ):
        monkeypatch.setenv(name, value)

    class Unauthorized(AuthError):
        code = "Neo.ClientError.Security.Unauthorized"

    class Driver:
        def __enter__(self):
            raise Unauthorized("The client is unauthorized; password s3cret")

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(neo4j.GraphDatabase, "driver", lambda *a, **k: Driver())
    with pytest.raises(fleet.FleetError) as err:
        fleet.initialize()
    text = str(err.value)
    assert "Neo.ClientError.Security.Unauthorized" in text and "NEO4J_PASSWORD" in text
    assert "s3cret" not in text
