"""Access-review export and MITRE ATT&CK tags on hops."""

import csv
import hashlib
import io

from conftest import ROOT

from foothold import vocab
from foothold.cli import main
from foothold.paths import evidence_for, load_findings
from foothold.sarif import to_sarif
from foothold.store import open_store

STORE = ROOT / "stores" / "acme.rl"


def _finding(fid):
    with open_store(STORE, readonly=True) as db:
        return next(f for f in load_findings(db) if f.id == fid)


def test_every_tag_has_a_confirmed_name():
    assert set(vocab.ATTACK_NAMES) >= {"T1677", "T1195.001", "T1078.004", "T1530", "T1555.006"}
    for hop_tags in (vocab.attack_ids("ALLOWED", "", None, "arn:aws:s3:::x"),):
        assert all(t in vocab.ATTACK_NAMES for t in hop_tags)


def test_hops_carry_attack_techniques():
    outsider = _finding("F-5b7793")
    assert [vocab.attack_ids_for(h) for h in outsider.hops] == [
        ["T1677"],
        ["T1548.005"],
        ["T1548.005"],
        ["T1530"],
    ]
    maintainer = _finding("F-5d572c")
    assert vocab.attack_ids_for(maintainer.hops[0]) == ["T1195.001"]
    assert vocab.attack_ids_for(maintainer.hops[-1]) == ["T1555.006"]
    priya = _finding("F-1a552d")
    assert vocab.attack_ids_for(priya.hops[0]) == ["T1552.001"]
    assert vocab.attack_ids_for(priya.hops[1]) == ["T1078.004"]


def test_why_and_sarif_show_the_tags(capsys):
    assert main(["why", str(STORE), "F-5b7793"]) == 0
    assert "ATT&CK T1677 Poisoned Pipeline Execution" in capsys.readouterr().out
    with open_store(STORE, readonly=True) as db:
        findings = load_findings(db)
        evidence = evidence_for(
            db, sorted({k for f in findings for h in f.hops for k in h.evidence})
        )
    log = to_sarif(findings, evidence)
    result = next(r for r in log["runs"][0]["results"] if r["properties"]["finding"] == "F-5b7793")
    assert "mitre-attack/T1677" in result["properties"]["tags"]


def test_access_review_markdown_has_header_and_one_section_per_jewel(tmp_path):
    out = tmp_path / "access-review.md"
    assert main(["reach", str(STORE), "--all", "--format", "markdown", "-o", str(out)]) == 0
    text = out.read_text()
    assert hashlib.sha256(STORE.read_bytes()).hexdigest() in text
    assert "Scanned at" in text and "Scan scope" in text
    assert "## acme-prod-customer-data" in text and "## db-password" in text
    assert "repos/acme-web/.github/workflows/preview.yml:16" in text


def test_access_review_csv_lists_every_node_with_route_and_first_hop_evidence(tmp_path):
    out = tmp_path / "access-review.csv"
    assert main(["reach", str(STORE), "--all", "--format", "csv", "-o", str(out)]) == 0
    rows = list(csv.DictReader(io.StringIO(out.read_text())))
    assert set(rows[0]) == {
        "jewel",
        "kind",
        "node",
        "key",
        "hops",
        "verdict",
        "route",
        "first_hop_evidence",
    }
    anyone = next(
        r for r in rows if r["key"] == "github:anyone" and r["jewel"].endswith("customer-data")
    )
    assert anyone["hops"] == "4" and anyone["verdict"] == "reachable"
    assert anyone["route"].startswith("Any GitHub user > build > gha-preview")
    assert anyone["first_hop_evidence"] == "repos/acme-web/.github/workflows/preview.yml:16"
