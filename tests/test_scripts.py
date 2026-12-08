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
