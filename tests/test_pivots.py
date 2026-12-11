"""Routes between jobs of one repository (foothold.pivots), offline."""

from __future__ import annotations

from pathlib import Path

import pytest

from foothold import pivots
from foothold.repo_scan import scan_workflows

DATA = Path(__file__).parent / "data" / "pivots"
FILES = {f".github/workflows/{p.name}": p.read_text() for p in sorted(DATA.glob("*.yml"))}


@pytest.fixture(scope="module")
def result() -> dict:
    return scan_workflows("example-org/app", FILES, sha="abc123")


def _route(result: dict, jewel: str) -> dict:
    found = [
        f for f in result["findings"] if f["foothold"] == "Any GitHub user" and f["jewel"] == jewel
    ]
    assert found, f"no route to {jewel}"
    return found[0]


def test_cache_poisoning_joins_an_outsider_job_to_the_release(result) -> None:
    f = _route(result, "secret NPM_TOKEN")
    assert f["verdict"] == "unknown"
    assert f["route"] == [
        "Any GitHub user",
        "triage.yml#label",
        "release.yml#publish",
        "secret NPM_TOKEN",
    ]
    check = next(c for c in result["checks"] if c["id"] == "cache-poisoning")
    assert check["file"].endswith("release.yml") and check["line"] == 14
    assert "triage.yml#label" in check["detail"]


def test_publishing_is_a_crown_jewel(result) -> None:
    f = _route(result, "packages published to npm")
    assert f["verdict"] == "unknown"


def test_a_write_token_in_an_outsider_job_can_push(result) -> None:
    check = next(c for c in result["checks"] if c["id"] == "outsider-can-push")
    assert check["job"] == "triage.yml#label" and check["severity"] == "high"
    hops = {h for f in result["findings"] for h in f["hop_types"]}
    assert "CAN_RUN_CODE_IN" in hops


def test_fork_pull_requests_reach_the_deploy_key_through_the_shared_runner() -> None:
    files = {k: v for k, v in FILES.items() if k.endswith(("pr.yml", "deploy.yml"))}
    result = scan_workflows("example-org/app", files)
    f = _route(result, "secret DEPLOY_KEY")
    assert f["verdict"] == "unknown"
    assert f["route"] == [
        "Any GitHub user",
        "pr.yml#test",
        "self-hosted runner (self-hosted,linux)",
        "deploy.yml#ship",
        "secret DEPLOY_KEY",
    ]
    assert any(c["id"] == "pr-runs-on-self-hosted" for c in result["checks"])


def test_cache_step_detection() -> None:
    def steps(*s):
        return {"steps": list(s)}

    assert pivots.cache_step(steps({"uses": "actions/setup-go@v5"}), "/j") == (
        "/j/steps/0/uses",
        "actions/setup-go",
    )
    assert (
        pivots.cache_step(steps({"uses": "actions/setup-go@v5", "with": {"cache": False}}), "/j")
        is None
    )
    assert pivots.cache_step(steps({"uses": "actions/setup-python@v5"}), "/j") is None
    assert pivots.cache_step(
        steps({"uses": "actions/setup-python@v5", "with": {"cache": "pip"}}), "/j"
    ) == ("/j/steps/0/with/cache", "actions/setup-python")
    assert pivots.cache_step(
        steps({"uses": "docker/build-push-action@v6", "with": {"cache-from": "type=gha"}}), "/j"
    )


def test_publish_detection() -> None:
    job = {
        "steps": [
            {"uses": "docker/build-push-action@v6", "with": {"push": False}},
            {"uses": "docker/build-push-action@v6", "with": {"push": True}},
            {"run": "uv build && uv publish"},
            {"run": "cargo publish --locked"},
        ]
    }
    assert [r for r, _ in pivots.publishes(job, "/j")] == [
        "a container registry",
        "PyPI",
        "crates.io",
    ]
