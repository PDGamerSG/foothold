"""Impostor commits: an action pinned to a SHA that only exists in a fork of the action."""

from __future__ import annotations

import pytest

from foothold import repo_scan
from foothold.repo_scan import RepoScanError, find_impostors, scan_workflows

GOOD = "a" * 40
BAD = "b" * 40
TAGGED = "c" * 40

WORKFLOW = f"""
name: release
on: push
permissions:
  contents: write
jobs:
  publish:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@{GOOD}
      - uses: good-org/setup-tool@{GOOD} # v1
      - uses: good-org/setup-tool/sub@{TAGGED}
      - uses: evil-fork/release-helper@{BAD} # v2
        with:
          token: ${{{{ secrets.NPM_TOKEN }}}}
"""
FILES = {".github/workflows/release.yml": WORKFLOW}


def fake_github(monkeypatch, calls: list[str] | None = None) -> None:
    """A GitHub API where BAD is on no branch or tag of its action, and the rest are."""

    def get(url, token, deadline, raw=False, accept=None):
        if calls is not None:
            calls.append(url)
        path = url.removeprefix(repo_scan.API)
        if path.endswith(("/good-org/setup-tool", "/evil-fork/release-helper")):
            return {"default_branch": "main"}
        if "/compare/" in path:
            sha = path.rsplit("...", 1)[1].split("?", 1)[0]
            return {"status": "behind" if sha == GOOD else "diverged"}
        if path.endswith("/tags?per_page=100"):
            return [{"name": "v1.2.0", "commit": {"sha": TAGGED}}]
        if path.endswith("/branches?per_page=100"):
            return [{"name": "main", "commit": {"sha": "f" * 40}}, {"name": "v2", "commit": {}}]
        if "/commits/" in path:
            return path.rsplit("/", 1)[1]
        raise RepoScanError("not_found", path)

    monkeypatch.setattr(repo_scan, "_get", get)


def test_only_the_commit_outside_the_actions_history_is_an_impostor(monkeypatch) -> None:
    fake_github(monkeypatch)
    found, notes = find_impostors(FILES, token="t", owner="example-org")
    assert list(found) == [f"evil-fork/release-helper@{BAD}"]
    assert "not on evil-fork/release-helper's default branch (main)" in found[list(found)[0]]
    assert notes == []


def test_first_party_and_own_actions_are_not_checked(monkeypatch) -> None:
    calls: list[str] = []
    fake_github(monkeypatch, calls)
    find_impostors(FILES, token="t", owner="good-org")
    assert not any("/actions/checkout" in c or "/good-org/" in c for c in calls)


def test_an_impostor_is_a_route_to_the_jobs_secret_with_evidence(monkeypatch) -> None:
    fake_github(monkeypatch)
    found, _ = find_impostors(FILES, token="t", owner="example-org")
    result = scan_workflows("example-org/app", FILES, sha="abc", impostors=found)
    check = next(c for c in result["checks"] if c["id"] == "impostor-commit")
    assert check["severity"] == "high" and check["line"] > 0
    assert BAD in check["detail"]
    routes = {(f["foothold"], f["jewel"]) for f in result["findings"]}
    assert (
        "Author of commit bbbbbbb in the fork network of evil-fork/release-helper",
        "secret NPM_TOKEN",
    ) in routes


def test_without_impostors_the_pinned_actions_are_no_route(monkeypatch) -> None:
    result = scan_workflows("example-org/app", FILES, sha="abc")
    assert not any(c["id"] == "impostor-commit" for c in result["checks"])
    assert not any("fork network" in f["foothold"] for f in result["findings"])


def test_a_commit_github_does_not_know_is_a_broken_pin_not_an_impostor(monkeypatch) -> None:
    fake_github(monkeypatch)
    real = repo_scan._get

    def get(url, token, deadline, raw=False, accept=None):
        if url.endswith(f"/commits/{BAD}"):
            raise RepoScanError("not_found", "no such commit")
        return real(url, token, deadline, raw, accept)

    monkeypatch.setattr(repo_scan, "_get", get)
    found, _ = find_impostors(FILES, token="t", owner="example-org")
    assert found == {}


def test_a_rate_limit_stops_the_check_with_a_note(monkeypatch) -> None:
    def get(url, token, deadline, raw=False, accept=None):
        raise RepoScanError("rate_limited", "GitHub's rate limit is used up; try later")

    monkeypatch.setattr(repo_scan, "_get", get)
    found, notes = find_impostors(FILES, token=None, owner="example-org")
    assert found == {} and notes and "stopped early" in notes[0]


@pytest.mark.parametrize("token,expect_checked", [(None, False), ("t", True)])
def test_scan_repo_checks_pins_only_with_a_token_by_default(monkeypatch, token, expect_checked):
    monkeypatch.setattr(
        repo_scan,
        "fetch_workflows",
        lambda repo, token=None, ref=None: {
            "files": FILES,
            "sha": "abc",
            "ref": "main",
            "default_branch": "main",
            "fork": False,
        },
    )
    seen = []
    monkeypatch.setattr(
        repo_scan, "find_impostors", lambda files, token, owner: (seen.append(1) or {}, [])
    )
    out = repo_scan.scan_repo("example-org/app", token)
    assert bool(seen) is expect_checked
    assert any("not checked" in n for n in out["notes"]) is not expect_checked
