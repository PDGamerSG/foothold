"""The web app reads one JSON export of the committed demo stores."""

import hashlib
import importlib.util
import json

from conftest import ROOT

COMMITTED = ROOT / "web" / "public" / "data" / "acme.json"


def _load():
    spec = importlib.util.spec_from_file_location(
        "export_site_data", ROOT / "scripts" / "export_site_data.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_export_has_the_viewer_data_and_derived_stats(tmp_path):
    mod = _load()
    out = tmp_path / "acme.json"
    assert mod.main(["--out", str(out)]) == 0
    data = json.loads(out.read_text())
    keys = ("scan", "findings", "remediations", "plan", "flows", "evidence", "graph", "queries")
    for key in keys:
        assert key in data
    s = data["stats"]
    assert s["routes"] == len(data["findings"]) == 13
    assert s["reachable"] + s["unknown"] == 13
    assert s["nodes"] == len(data["graph"]["nodes"])
    assert s["edges"] == len(data["graph"]["edges"])
    assert s["plan_patches"] == len(data["plan"]["steps"]) == 5
    assert s["closed_by_plan"] == len(data["plan"]["closed"]) == 12
    assert s["flows"] == 8 and s["flows_broken"] == 0


def test_pr_example_matches_the_readme_diff():
    pr = _load().pr_example()
    assert (pr["opened"], pr["closed"], pr["changed"], pr["unchanged"]) == (4, 0, 2, 7)
    opened = [r for r in pr["rows"] if r["kind"] == "opened"]
    assert "F-5b7793" in {r["id"] for r in opened}
    row = next(r for r in opened if r["id"] == "F-5b7793")
    assert row["route"][0] == "Any GitHub user" and row["route"][-1] == "acme-prod-customer-data"


def test_export_leaves_the_stores_unchanged(tmp_path):
    mod = _load()
    stores = [ROOT / "stores" / "acme.rl", ROOT / "stores" / "acme-history.rl"]
    before = [_sha(p) for p in stores]
    mod.main(["--out", str(tmp_path / "x.json")])
    assert [_sha(p) for p in stores] == before


def test_committed_site_data_is_current():
    fresh = json.loads(_load().dumps(_load().build()))
    assert json.loads(COMMITTED.read_text()) == fresh, (
        "web/public/data/acme.json is stale: run `uv run scripts/refresh_store.sh`"
    )
