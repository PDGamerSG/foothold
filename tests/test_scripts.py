"""Smoke tests for the evaluation scripts."""

import importlib.util

from conftest import ROOT

from foothold.scan import run_scan


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_bench_generator_writes_a_scannable_account(tmp_path):
    bench = _load("bench_scale")
    bench.generate(tmp_path / "input", 200)
    result = run_scan(tmp_path / "input", tmp_path / "s.rl")
    assert result.findings
    assert not [n for n in result.notes if "not in" in n]


def test_census_counts_the_acme_repositories_without_naming_them():
    census = _load("census")
    totals = census.count(ROOT / "fixtures" / "acme" / "repos")
    assert totals["repositories"] == 2 and totals["with_aws_oidc_job"] == 2
    assert totals["oidc_job_started_by_outsiders"] == 1
    assert totals["oidc_job_with_ci_agent_outsiders_can_start"] == 1
    assert all(isinstance(v, int) for v in totals.values())


def test_backtest_summary_keeps_the_tj_actions_route_with_its_lines():
    import json

    from foothold.repo_scan import scan_workflows

    backtests = _load("run_backtests")
    wf = (
        "on: push\n"
        "jobs:\n"
        "  docs:\n"
        "    runs-on: ubuntu-latest\n"
        "    env:\n"
        "      KEY: ${{ secrets.API_KEY }}\n"
        "    steps:\n"
        "      - uses: tj-actions/changed-files@v45\n"
    )
    result = scan_workflows("example-org/app", {".github/workflows/docs.yml": wf}, sha="abc")
    s = backtests.summarize(result)
    assert [(u["job"], u["line"], u["uses"]) for u in s["uses"]] == [
        ("docs.yml#docs", 8, "tj-actions/changed-files@v45")
    ]
    routes = s["routes_from_maintainer"]
    assert routes["count"] == 1 and routes["reaches"] == ["secret API_KEY"]
    assert routes["examples"][0]["route"] == (
        "Maintainer of tj-actions/changed-files -> docs.yml#docs -> secret API_KEY"
    )
    assert routes["examples"][0]["evidence"][0].startswith(".github/workflows/docs.yml:8 ")

    # The committed results match the cases the script runs, all at commits before the attack.
    committed = json.loads((ROOT / "eval" / "backtests" / "tj-actions.json").read_text())
    cases = {c["repo"]: c for c in committed["cases"]}
    assert set(cases) == {c["repo"] for c in backtests.CASES}
    for case in backtests.CASES:
        before = cases[case["repo"]]["before"]
        assert before["sha"] == case["before"] and before["date"] < "2025-03-14"
