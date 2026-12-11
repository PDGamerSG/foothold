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
