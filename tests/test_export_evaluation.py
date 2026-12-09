"""The Evaluation page reads one JSON export of measured results (scripts/export_evaluation.py)."""

import importlib.util
import json

import pytest
from conftest import ROOT
from test_incidents import CASES

COMMITTED = ROOT / "web" / "public" / "data" / "evaluation.json"


def _load():
    spec = importlib.util.spec_from_file_location(
        "export_evaluation", ROOT / "scripts" / "export_evaluation.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def fresh() -> dict:
    return _load().build()


def test_committed_evaluation_data_is_current(fresh):
    assert json.loads(COMMITTED.read_text()) == json.loads(json.dumps(fresh)), (
        "web/public/data/evaluation.json is stale: run `uv run python scripts/export_evaluation.py`"
    )


def test_incident_footholds_are_the_test_labels():
    assert _load().INCIDENT_FOOTHOLDS == {folder: foothold for folder, foothold, _, _ in CASES}


def test_iam_vulnerable_current_run_is_the_last_readme_row(fresh):
    iam = fresh["iam_vulnerable"]
    last, first = iam["runs"][-1], iam["runs"][0]
    d = iam["default"]
    assert (d["found"], d["escalations"], d["missed"], d["unknown"]) == (
        last["found"],
        last["of"],
        last["missed"],
        last["unknown"],
    )
    assert d["false_alarms"] == last["false_alarms"] == 0
    assert first["run"].startswith("First run") and first["of"] == d["escalations"]
    o, m = iam["optional"], iam["module_runs"][-1]
    assert (o["found"], o["unknown"], o["missed"]) == (m["found"], m["unknown"], m["missed"])
    assert {s["id"] for s in iam["not_found"]} >= {"privesc2"}


def test_independent_check_and_incidents_all_hold(fresh):
    assert fresh["oracle"]["identical"]
    assert fresh["oracle"]["oracle_routes"] == fresh["oracle"]["foothold_routes"]
    for row in fresh["incidents"]:
        assert row["found"] and row["evidence_on_every_hop"] and row["fixes_accepted"] >= 1, row


def test_rehearsal_rolls_back_and_routes_match_the_live_query(fresh):
    r = fresh["rehearsal"]
    assert r["unchanged"] and all(f["rolled_back"] for f in r["fixes"])
    routes = fresh["flat"]["acme"]["routes"]["rows"]
    assert {f["routes_before"] for f in r["fixes"]} == {len(routes)}
    assert len(routes) == fresh["oracle"]["foothold_routes"]


def test_repo_warnings_cover_every_repository(fresh):
    repos = fresh["flat"]["repos"]
    assert len(repos["per_repo"]) == repos["repositories"]
    assert sum(r["warnings"] for r in repos["per_repo"]) == sum(repos["by_check"].values())


def test_scale_table_is_parsed_from_the_readme(fresh):
    rows = fresh["scale"]["rows"]
    assert [r["principals"] for r in rows] == [1000, 5000, 10000]
    assert all(r["path_query_ms"] < 1000 for r in rows)
    assert "Relate" in fresh["scale"]["machine"]
