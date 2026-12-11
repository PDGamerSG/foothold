"""foothold repo: one repository's workflows as a CI attack graph, offline in tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from foothold import repo_scan
from foothold.cli import main
from foothold.repo_scan import RepoScanError, check_repo, scan_workflows

DATA = Path(__file__).parent / "data" / "repo_scan"
FILES = {f".github/workflows/{p.name}": p.read_text() for p in sorted(DATA.glob("*.yml"))}


@pytest.fixture(scope="module")
def result() -> dict:
    return scan_workflows("example-org/app", FILES, sha="abc123")


def _routes(r: dict) -> set[tuple[str, str, str]]:
    return {(f["foothold"], f["jewel"], f["verdict"]) for f in r["findings"]}


def test_an_outsider_reaches_the_secret_and_write_token_of_the_preview_job(result) -> None:
    routes = _routes(result)
    assert ("Any GitHub user", "secret NPM_TOKEN", "reachable") in routes
    assert ("Any GitHub user", "GITHUB_TOKEN contents: write", "reachable") in routes
    # The cloud side is not scanned, so the role is reached with an unknown last hop.
    assert ("Any GitHub user", "AWS role preview", "unknown") in routes


def test_every_hop_has_file_and_line_evidence(result) -> None:
    f = next(x for x in result["findings"] if x["jewel"] == "secret NPM_TOKEN")
    assert f["route"] == ["Any GitHub user", "preview.yml#build", "secret NPM_TOKEN"]
    assert all(e and e["file"] == ".github/workflows/preview.yml" for e in f["evidence"])
    assert all(e["line"] > 0 for e in f["evidence"])


def test_the_maintainer_of_a_tagged_action_reaches_the_runner_and_the_deploy_key(result) -> None:
    routes = _routes(result)
    assert (
        "Maintainer of third-party-example/lint-action",
        "secret DEPLOY_KEY",
        "reachable",
    ) in routes
    assert any(j.startswith("self-hosted runner") for _, j, _ in routes)


def test_checks_name_the_rule_file_and_line(result) -> None:
    by_id = {}
    for c in result["checks"]:
        by_id.setdefault(c["id"], c)
    assert by_id["outsider-runs-code"]["severity"] == "high"
    assert "2026-12-02" in by_id["outsider-runs-code"]["detail"]
    assert "CVE-2026-33634" in by_id["known-compromised-action"]["detail"]
    assert by_id["curl-pipe-shell"]["line"] == 11
    assert by_id["no-permissions"]["file"] == ".github/workflows/scan.yml"
    assert by_id["self-hosted-runner"]["severity"] == "medium"  # no outsider starts that job
    assert by_id["dangerous-checkout"]["severity"] == "high"
    assert by_id["dangerous-checkout"]["line"] == 15
    assert len(result["checks"]) == len(
        {(c["id"], c["file"], c["line"], c["detail"]) for c in result["checks"]}
    )


def test_named_queries_run_on_the_repository_graph(result) -> None:
    assert result["sha"] == "abc123"
    assert result["queries"]["choke-points"]["rows"]
    exposure = {r["foothold"]: r for r in result["queries"]["exposure"]["rows"]}
    assert exposure["Any GitHub user"]["crown_jewels"] >= 3
    assert result["summary"]["from_anyone"] >= 3


def test_paths_outside_the_workflow_folder_are_refused() -> None:
    with pytest.raises(RepoScanError) as exc:
        scan_workflows("example-org/app", {"../etc/passwd": "x"})
    assert exc.value.code == "bad_repo"


@pytest.mark.parametrize("bad", ["", "owner", "owner/name/extra", "own er/x", "a/" + "b" * 101])
def test_repository_names_are_checked(bad: str) -> None:
    with pytest.raises(RepoScanError):
        check_repo(bad)


def test_fetch_talks_only_to_the_github_api(monkeypatch) -> None:
    with pytest.raises(RepoScanError) as exc:
        repo_scan._get("https://example.com/x", None, 1e12)
    assert exc.value.code == "upstream"


def test_cli_scans_a_local_folder(tmp_path: Path, capsys) -> None:
    wf = tmp_path / ".github" / "workflows"
    wf.mkdir(parents=True)
    for p in DATA.glob("*.yml"):
        (wf / p.name).write_text(p.read_text())
    assert main(["repo", "example-org/app", "--path", str(tmp_path), "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["summary"]["high"] >= 1


def test_one_store_for_many_repositories_joins_shared_footholds(tmp_path: Path) -> None:
    from foothold.repo_scan import build_org_store

    scan_only = {".github/workflows/scan.yml": FILES[".github/workflows/scan.yml"]}
    org = build_org_store(
        "example-org", {"example-org/app": FILES, "example-org/lib": scan_only}, tmp_path / "o.rl"
    )
    assert org["repositories"] == 2 and org["graph"]["nodes"] > 0
    shared = {r["foothold"]: r for r in org["queries"]["shared-footholds"]["rows"]}
    # The maintainer of the tagged lint action is one node that reaches both repositories.
    assert shared["Maintainer of third-party-example/lint-action"]["repositories"] == 2
    secrets = org["queries"]["secrets-at-risk"]["rows"]
    assert {"repository": "example-org/app", "secret": "secret NPM_TOKEN"}.items() <= next(
        r for r in secrets if r["secret"] == "secret NPM_TOKEN"
    ).items()
    jobs = org["queries"]["repo-choke-jobs"]["rows"]
    assert len({(r["repository"], r["job"]) for r in jobs}) == len(jobs)


def test_a_workflow_that_is_not_valid_yaml_is_reported_and_the_rest_still_scanned() -> None:
    good = (
        "on: push\n"
        "jobs:\n"
        "  docs:\n"
        "    runs-on: ubuntu-latest\n"
        "    env:\n"
        "      KEY: ${{ secrets.API_KEY }}\n"
        "    steps:\n"
        "      - uses: tj-actions/changed-files@v45\n"
    )
    # A tab where YAML wants spaces: PyYAML refuses it. GitHub's parser may not, so the file is
    # reported high and the scan says it is incomplete, rather than quietly dropping its routes.
    bad = "on: push\njobs:\n  build:\n\truns-on: ubuntu-latest\n"
    r = scan_workflows(
        "example-org/app",
        {".github/workflows/docs.yml": good, ".github/workflows/broken.yml": bad},
    )
    bad_checks = [c for c in r["checks"] if c["id"] == "unparseable-workflow"]
    assert len(bad_checks) == 1
    c = bad_checks[0]
    assert c["file"] == ".github/workflows/broken.yml"
    assert c["line"] == 4
    assert c["severity"] == "high"
    assert "not reported" in c["detail"]
    assert r["summary"]["unparsed"] == [".github/workflows/broken.yml"]
    # The valid file is still scanned: the tag owner reaches its secret.
    assert any(
        f["foothold"] == "Maintainer of tj-actions/changed-files" for f in r["findings"]
    )


def test_a_repository_whose_only_workflow_is_invalid_scans_to_no_routes() -> None:
    r = scan_workflows("example-org/app", {".github/workflows/x.yml": "jobs: [\n"})
    assert r["summary"]["routes"] == 0
    assert [c["id"] for c in r["checks"]] == ["unparseable-workflow"]
    assert r["summary"]["unparsed"] == [".github/workflows/x.yml"]
    assert r["summary"]["high"] == 1


# --- --ref: the workflows at a given commit, tag or branch (network mocked) ---------------

SHA = "0123456789abcdef0123456789abcdef01234567"
HEAD = "fedcba9876543210fedcba9876543210fedcba98"
CI = "on: push\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make\n"


def _fake_github(monkeypatch) -> list[tuple[str, str | None]]:
    """Answer the GitHub API calls fetch_workflows makes; record each (url, accept)."""
    calls: list[tuple[str, str | None]] = []

    def get(url, token, deadline, raw=False, accept=None):
        calls.append((url, accept))
        api = repo_scan.API + "/repos/example-org/app"
        if url == api:
            return {"private": False, "visibility": "public", "default_branch": "main"}
        if url == api + "/git/ref/heads/main":
            return {"object": {"sha": HEAD}}
        if url.startswith(api + "/commits/"):
            assert accept == "application/vnd.github.sha"
            return SHA + "\n"
        if url.startswith(api + "/contents/.github/workflows?ref="):
            return [{"type": "file", "name": "ci.yml", "path": ".github/workflows/ci.yml"}]
        if url.startswith(api + "/contents/.github/workflows/ci.yml?ref="):
            assert raw
            return CI
        raise AssertionError(f"unexpected call {url}")

    monkeypatch.setattr(repo_scan, "_get", get)
    return calls


def test_fetch_at_a_ref_resolves_it_to_a_commit_and_reads_the_files_there(monkeypatch) -> None:
    calls = _fake_github(monkeypatch)
    got = repo_scan.fetch_workflows("example-org/app", "tok", ref="v45")
    assert got["sha"] == SHA and got["ref"] == "v45" and got["default_branch"] == "main"
    assert got["files"] == {".github/workflows/ci.yml": CI}
    urls = [u for u, _ in calls]
    assert repo_scan.API + "/repos/example-org/app/commits/v45" in urls
    assert not any("/git/ref/heads/" in u for u in urls)
    assert all(u.endswith(f"?ref={SHA}") for u in urls if "/contents/" in u)


def test_fetch_without_a_ref_reads_the_default_branch_head(monkeypatch) -> None:
    calls = _fake_github(monkeypatch)
    got = repo_scan.fetch_workflows("example-org/app")
    assert got["sha"] == HEAD and got["ref"] == "main"
    assert not any("/commits/" in u for u, _ in calls)


def test_a_branch_with_a_slash_stays_one_path(monkeypatch) -> None:
    calls = _fake_github(monkeypatch)
    repo_scan.fetch_workflows("example-org/app", ref="release/1.x")
    assert repo_scan.API + "/repos/example-org/app/commits/release/1.x" in [u for u, _ in calls]


@pytest.mark.parametrize(
    "bad", ["", "a b", "../main", "main..dev", "-x", "/main", "main/", "v1.lock", "a?b", "x#y"]
)
def test_refs_are_checked_before_any_request(monkeypatch, bad: str) -> None:
    calls = _fake_github(monkeypatch)
    with pytest.raises(RepoScanError) as exc:
        repo_scan.fetch_workflows("example-org/app", ref=bad)
    assert exc.value.code == "bad_ref" and calls == []


def test_a_ref_github_does_not_name_a_commit_for_is_refused(monkeypatch) -> None:
    monkeypatch.setattr(repo_scan, "_get", lambda *a, **k: "<html>not a sha</html>")
    with pytest.raises(RepoScanError) as exc:
        repo_scan._commit_sha("example-org/app", "v1", None, 1e12)
    assert exc.value.code == "upstream"


def _http_error(monkeypatch, code: int, headers: dict) -> None:
    import email.message
    import urllib.error

    msg = email.message.Message()
    for k, v in headers.items():
        msg[k] = v

    def urlopen(req, timeout):
        raise urllib.error.HTTPError(req.full_url, code, "error", msg, None)

    monkeypatch.setattr(repo_scan.urllib.request, "urlopen", urlopen)


def test_an_unknown_ref_is_not_found_and_a_spent_rate_limit_says_so(monkeypatch) -> None:
    url = repo_scan.API + "/repos/example-org/app/commits/nope"
    _http_error(monkeypatch, 422, {})
    with pytest.raises(RepoScanError) as exc:
        repo_scan._get(url, None, 1e12, accept="application/vnd.github.sha")
    assert exc.value.code == "not_found"
    _http_error(monkeypatch, 403, {"x-ratelimit-remaining": "0"})
    with pytest.raises(RepoScanError) as exc:
        repo_scan._get(url, None, 1e12, accept="application/vnd.github.sha")
    assert exc.value.code == "rate_limited"


def test_cli_passes_the_ref_and_keeps_the_scanned_commit(monkeypatch, capsys) -> None:
    _fake_github(monkeypatch)
    assert main(["repo", "example-org/app", "--ref", "v45", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["sha"] == SHA and out["ref"] == "v45" and out["default_branch"] == "main"
    assert main(["repo", "example-org/app", "--ref", "v45"]) == 0
    assert f"at {SHA[:12]} (v45)" in capsys.readouterr().out


def test_cli_refuses_a_ref_with_a_local_folder(tmp_path: Path, capsys) -> None:
    assert main(["repo", "example-org/app", "--path", str(tmp_path), "--ref", "v1"]) == 2
    assert "not both" in capsys.readouterr().out
