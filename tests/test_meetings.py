"""Security calls linked to the graph, and Pulse: what the calls said, checked against the scan."""

from __future__ import annotations

import importlib.util
import json

import pytest
from conftest import ROOT

from foothold import meetings, pulse
from foothold.cli import main
from foothold.store import open_store, query

STORE = ROOT / "stores" / "acme.rl"
MEETINGS_STORE = ROOT / "stores" / "acme-meetings.rl"
FOLDER = ROOT / "fixtures" / "acme" / "meetings"
DATA = ROOT / "web" / "public" / "data"


@pytest.fixture(scope="module")
def linked():
    ms = meetings.load(FOLDER)
    with open_store(STORE, readonly=True) as db:
        meetings.link(db, ms)
    return {u.text[:30]: u for m in ms for u in m.utterances}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("m") / "acme-meetings.rl"
    meetings.write(STORE, meetings.load(FOLDER), out)
    return out


def _u(linked, start: str):
    return next(u for k, u in linked.items() if k.startswith(start))


@pytest.mark.parametrize(
    "text,claim",
    [
        ("gha-preview ka permission maine hata diya, woh fix ho gaya hai.", "closed"),
        ("runner-aws-keys rotate kar diye hain", "closed"),
        ("Isko next sprint mein fix karenge.", "planned"),
        ("aws-helper ko hata do.", "planned"),
        ("changed-files ka risk abhi accept kar lete hain", "accepted"),
        ("We removed the wildcard yesterday.", "closed"),
        ("Chalo shuru karte hain.", None),
    ],
)
def test_claims_are_read_in_hinglish_and_english(text, claim):
    assert meetings.claim_of(text) == claim


def test_sentences_name_scanned_nodes_and_people(linked):
    u = _u(linked, "Haan, gha-preview")
    assert u.identity == "dev-priya"
    assert [n["key"] for n in u.mentions] == ["arn:aws:iam::111122223333:role/gha-preview"]
    job = _u(linked, "Chalo shuru")
    assert {n["name"] for n in job.mentions} == {"gha-preview", "preview.yml#build"}


def test_a_closed_claim_on_a_hop_still_reachable_is_a_contradiction(linked):
    u = _u(linked, "Haan, gha-preview")
    assert u.claim == "closed" and "F-5b7793" in u.contradicts
    keys = _u(linked, "runner-aws-keys rotate")
    assert keys.claim == "closed" and keys.contradicts  # a new key keeps the same rights


def test_an_accepted_risk_is_linked_to_the_findings_it_names(linked):
    recorded = _u(linked, "Lena ke acme-prod")
    assert recorded.accepts == ["F-1df10a"]
    unrecorded = _u(linked, "changed-files action")
    assert unrecorded.accepts and "F-1df10a" not in unrecorded.accepts


def test_the_store_holds_the_meetings_without_changing_the_scan(built):
    with open_store(built, readonly=True) as db:
        assert query(db, "MATCH (m:Meeting) RETURN count(m) AS c")[0]["c"] == 2
        assert query(db, "MATCH (:Utterance)-[r:MENTIONS]->() RETURN count(r) AS c")[0]["c"] > 15
        findings = query(db, "MATCH (f:Finding) RETURN f.key AS k ORDER BY k")
    with open_store(STORE, readonly=True) as db:
        assert findings == query(db, "MATCH (f:Finding) RETURN f.key AS k ORDER BY k")


def test_pulse_finds_each_kind_of_risk(built):
    with open_store(built, readonly=True) as db:
        items = pulse.risks(db)
    cats = {r["category"] for r in items}
    assert cats == {"contradiction", "unrecorded_acceptance", "expiring", "undiscussed"}
    contra = next(r for r in items if r["category"] == "contradiction")
    assert contra["severity"] == "high" and contra["sources"][0]["kind"] == "meeting"
    assert any(s["kind"] == "evidence" and s["line"] for s in contra["sources"])
    # The accepted risk with an exception is not unrecorded.
    unrec = [r for r in items if r["category"] == "unrecorded_acceptance"]
    assert all("F-1df10a" not in r["findings"] for r in unrec)
    # Highest score first, stable ids.
    assert [r["score"] for r in items] == sorted((r["score"] for r in items), reverse=True)
    assert len({r["id"] for r in items}) == len(items)


def test_expiry_depends_on_the_date(built):
    with open_store(built, readonly=True) as db:
        later = pulse.risks(db, as_of="2027-07-15")
        far = pulse.risks(db, as_of="2025-01-01")
    exp = next(r for r in later if r["category"] == "expiring")
    assert exp["severity"] == "high" and "ended" in exp["title"]
    assert not any(r["category"] == "expiring" for r in far)


def test_markdown_brief_quotes_the_call_and_cites_files(built):
    with open_store(built, readonly=True) as db:
        md = pulse.markdown(pulse.risks(db), "x.rl")
    assert md.startswith("# Foothold pulse")
    assert "“Haan, gha-preview" in md and "preview.yml:" in md


def test_cli_link_show_and_pulse(tmp_path, capsys):
    out = tmp_path / "m.rl"
    assert main(["meetings", "link", str(STORE), str(FOLDER), "--out", str(out)]) == 0
    capsys.readouterr()
    assert main(["pulse", str(out), "--json"]) == 1  # high risks
    assert json.loads(capsys.readouterr().out)["summary"]["total"] >= 4
    assert main(["pulse", str(out), "--json", "--category", "expiring"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert {r["category"] for r in got["risks"]} == {"expiring"}
    assert main(["pulse", str(STORE)]) == 2  # no meetings in the plain scan
    assert main(["meetings", "show", str(STORE), str(FOLDER), "--json"]) == 0


def test_committed_meetings_store_is_current(built):
    with open_store(built, readonly=True) as fresh, open_store(MEETINGS_STORE, readonly=True) as c:
        assert pulse.risks(c) == pulse.risks(fresh), (
            "stores/acme-meetings.rl is stale: run `uv run scripts/refresh_store.sh`"
        )


def test_committed_web_data_is_current():
    spec = importlib.util.spec_from_file_location(
        "export_site_data", ROOT / "scripts" / "export_site_data.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    m, p = mod.build_meetings()
    stale = "is stale: run `uv run python scripts/export_site_data.py`"
    assert json.loads((DATA / "meetings.json").read_text()) == json.loads(mod.dumps(m)), stale
    assert json.loads((DATA / "pulse.json").read_text()) == json.loads(mod.dumps(p)), stale


def test_mcp_pulse_tool(built):
    from foothold import mcp_tools

    with open_store(built, readonly=True) as db:
        got = mcp_tools.pulse(db, "contradiction")
    assert got["risks"] and {r["category"] for r in got["risks"]} == {"contradiction"}
    with open_store(STORE, readonly=True) as db:
        assert mcp_tools.pulse(db)["risks"] == []
