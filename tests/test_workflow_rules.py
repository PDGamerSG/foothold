"""Single-file workflow checks and the routes the new outsider inputs open, offline."""

from __future__ import annotations

from pathlib import Path

import pytest

from foothold import workflow_rules
from foothold.repo_scan import scan_workflows

DATA = Path(__file__).parent / "data" / "workflow_rules"
FILES = {f".github/workflows/{p.name}": p.read_text() for p in sorted(DATA.glob("*.yml"))}


@pytest.fixture(scope="module")
def result() -> dict:
    return scan_workflows("example-org/app", FILES, sha="abc123")


def _checks(result: dict, rule: str) -> list[dict]:
    return [c for c in result["checks"] if c["id"] == rule]


def _one(result: dict, rule: str) -> dict:
    found = _checks(result, rule)
    assert found, f"no {rule} check"
    return found[0]


def test_github_script_injection_lets_an_outsider_run_code(result) -> None:
    runs = [c for c in _checks(result, "outsider-runs-code") if c["file"].endswith("comment.yml")]
    details = " ".join(c["detail"] for c in runs)
    assert "github-script" in details
    assert "`gh pr checkout` fetches the pull request head" in details


def test_a_merge_ref_checkout_counts_as_the_pull_request_head(result) -> None:
    c = next(c for c in _checks(result, "outsider-runs-code") if c["file"].endswith("merge.yml"))
    assert c["line"] == 9
    # The build step after the checkout runs the pull request's own scripts.
    assert "`npm ci` runs the pull request's own scripts" in c["detail"]
    routes = {(f["foothold"], f["jewel"]) for f in result["findings"]}
    assert ("Any GitHub user", "secret NPM_TOKEN") in routes


def test_workflow_level_checks_point_at_their_lines(result) -> None:
    insecure = _one(result, "insecure-commands")
    assert insecure["severity"] == "high"  # an outsider can start the workflow
    assert insecure["line"] == 6
    perms = [
        c for c in _checks(result, "excessive-permissions") if c["file"].endswith("comment.yml")
    ]
    assert perms and perms[0]["line"] == 7


def test_bot_condition_and_unsound_conditions(result) -> None:
    assert _one(result, "bot-conditions")["line"] == 10
    unsound = _one(result, "unsound-condition")
    assert unsound["file"].endswith("reusable.yml")
    contains = _one(result, "unsound-contains")
    assert "refs/heads/main refs/heads/release" in contains["detail"]


def test_github_env_write_in_an_outsider_started_job(result) -> None:
    c = _one(result, "github-env")
    assert c["severity"] == "high" and c["line"] == 20


def test_container_rules(result) -> None:
    assert _one(result, "hardcoded-container-credentials")["line"] == 14
    images = {c["detail"].split(":", 1)[0] for c in _checks(result, "unpinned-image")}
    assert "example-vendor/builder" in images
    assert "postgres" in images
    assert "example-vendor/signer" in images
    severities = {
        c["detail"].split(":")[0]: c["severity"] for c in _checks(result, "unpinned-image")
    }
    assert severities["example-vendor/builder"] == "medium"  # :latest floats
    assert severities["postgres"] == "low"


def test_the_publisher_of_an_unpinned_image_is_a_foothold(result) -> None:
    footholds = set(result["footholds"])
    assert "Publisher of example-vendor/builder" in footholds
    assert "Publisher of example-vendor/signer" in footholds
    # Docker official images are not counted as third-party footholds.
    assert "Publisher of postgres" not in footholds


def test_secret_handling_rules(result) -> None:
    assert _one(result, "secrets-inherit")["file"].endswith("release.yml")
    assert _one(result, "overprovisioned-secrets")["file"].endswith("reusable.yml")
    assert _one(result, "unredacted-secrets")["line"] == 28
    publish = _checks(result, "use-trusted-publishing")
    assert {c["title"] for c in publish} == {"Publishes to PyPI with a long-lived token"}
    assert len(publish) == 2
    assert _one(result, "debug-enabled")["severity"] == "low"


def test_artipacked_upload_of_the_checkout(result) -> None:
    c = _one(result, "artipacked")
    assert c["line"] == 31


def test_no_rule_fires_on_a_clean_workflow() -> None:
    clean = {
        "on": {"pull_request": {}},
        "permissions": {"contents": "read"},
        "jobs": {
            "t": {
                "runs-on": "ubuntu-latest",
                "if": "${{ github.event.pull_request.draft == false }}",
                "steps": [
                    {
                        "uses": "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
                        "with": {"persist-credentials": False},
                    },
                    {"run": "echo ok >> $GITHUB_STEP_SUMMARY"},
                    {
                        "uses": "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02",
                        "with": {"path": "dist/"},
                    },
                ],
            }
        },
    }
    assert workflow_rules.workflow_checks(clean) == []
    assert workflow_rules.job_checks(clean, "t", clean["jobs"]["t"]) == []


def test_image_names() -> None:
    assert workflow_rules.image_name("ghcr.io/o/i:1.2@sha256:" + "a" * 64) == "ghcr.io/o/i"
    assert workflow_rules.image_name("localhost:5000/o/i:2") == "localhost:5000/o/i"
    assert workflow_rules.image_pinned("o/i@sha256:" + "b" * 64)
    assert workflow_rules.official_image("node:20")
    assert not workflow_rules.official_image("bitnami/node:20")


def test_app_token_for_the_whole_installation(result) -> None:
    c = _one(result, "github-app")
    assert c["file"].endswith("release.yml") and c["severity"] == "medium"
    assert "every repository" in c["title"]
