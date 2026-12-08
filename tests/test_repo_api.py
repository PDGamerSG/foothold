"""POST /api/v1/scan-repo, offline: a fake scanner stands in for foothold.repo_scan."""

import importlib.util

import pytest
from conftest import ROOT

from foothold.repo_api import RateLimiter, RepoService, client_key, valid_repo

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("starlette") is None, reason="api extra not installed"
)

STORE = ROOT / "stores" / "acme.rl"
API = "/api/v1"


class RepoScanError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class FakeScanner:
    def __init__(self):
        self.calls = []
        self.tokens = []
        self.fail = {}

    def __call__(self, repo, token):
        self.calls.append(repo)
        self.tokens.append(token)
        if repo in self.fail:
            raise RepoScanError(*self.fail[repo])
        return {"findings": [{"id": "F-1", "verdict": "unknown"}], "sha": "abc123"}


@pytest.fixture
def setup():
    from starlette.testclient import TestClient

    from foothold.api import create_app

    clock, scanner = Clock(), FakeScanner()
    service = RepoService(
        token="t0ken",
        featured=("PDGamerSG/foothold", "not a repo"),
        scanner=scanner,
        per_client=2,
        overall=3,
        clock=clock,
    )
    with TestClient(create_app(STORE, repos=service, mcp=False)) as c:
        yield c, scanner, clock


def _scan(c, repo, ip="198.51.100.7"):
    return c.post(f"{API}/scan-repo", json={"repo": repo}, headers={"CF-Connecting-IP": ip})


@pytest.mark.parametrize(
    "repo, expected",
    [
        ("octo-org/my.repo_1", "octo-org/my.repo_1"),
        (" octo/repo.git ", "octo/repo"),
        ("octo", None),
        ("octo/repo/extra", None),
        ("../etc/passwd", None),
        ("octo/..", None),
        ("https://github.com/octo/repo", None),
        ("o" * 40 + "/repo", None),
        (42, None),
    ],
)
def test_valid_repo(repo, expected):
    assert valid_repo(repo) == expected


def test_scan_repo_returns_the_scan_and_never_the_token(setup):
    c, scanner, _ = setup
    r = _scan(c, "PDGamerSG/foothold")
    assert r.status_code == 200
    out = r.json()
    assert out["repo"] == "PDGamerSG/foothold" and out["featured"] is True
    assert out["cached"] is False and out["findings"][0]["id"] == "F-1"
    assert scanner.tokens == ["t0ken"] and "t0ken" not in r.text
    assert c.get(f"{API}/repos").json() == {"featured": ["PDGamerSG/foothold"]}


def test_results_are_cached_per_repository_for_ten_minutes(setup):
    c, scanner, clock = setup
    assert _scan(c, "octo/repo").json()["cached"] is False
    again = _scan(c, "Octo/Repo", ip="203.0.113.9").json()
    assert again["cached"] is True and scanner.calls == ["octo/repo"]
    clock.now += 601
    assert _scan(c, "octo/repo").json()["cached"] is False
    assert scanner.calls == ["octo/repo", "octo/repo"]


def test_rate_limits_per_client_and_for_the_whole_server(setup):
    c, _, clock = setup
    assert _scan(c, "a/one").status_code == 200
    assert _scan(c, "a/two").status_code == 200
    third = _scan(c, "a/three")
    assert third.status_code == 429 and third.json()["error"]["code"] == "rate_limited"
    assert 1 <= int(third.headers["Retry-After"]) <= 60
    assert _scan(c, "a/one").status_code == 200  # cached answers are not limited
    assert _scan(c, "b/one", ip="203.0.113.1").status_code == 200  # third scan overall
    assert _scan(c, "b/two", ip="203.0.113.2").status_code == 429  # server-wide limit
    clock.now += 3601
    assert _scan(c, "b/two", ip="203.0.113.2").status_code == 200


@pytest.mark.parametrize(
    "code, status, public",
    [
        ("not_found", 404, "not_found"),
        ("private_or_missing", 404, "private_or_missing"),
        ("too_large", 422, "too_large"),
        ("rate_limited", 503, "github_rate_limited"),
        ("upstream", 502, "upstream"),
        ("bad_repo", 400, "bad_repo"),
    ],
)
def test_scanner_errors_become_json_errors(setup, code, status, public):
    c, scanner, _ = setup
    scanner.fail["octo/broken"] = (code, f"{code} happened")
    r = _scan(c, "octo/broken")
    assert r.status_code == status
    assert r.json()["error"] == {"code": public, "message": f"{code} happened"}


def test_bad_requests(setup):
    c, scanner, _ = setup
    assert _scan(c, "not-a-repo").status_code == 400
    assert c.post(f"{API}/scan-repo", json={}).status_code == 400
    assert c.post(f"{API}/scan-repo", json=["octo/repo"]).status_code == 400
    assert scanner.calls == []


def test_repo_endpoints_exist_only_when_enabled():
    from starlette.testclient import TestClient

    from foothold.api import create_app

    with TestClient(create_app(STORE, mcp=False)) as c:
        assert f"{API}/scan-repo" not in {e["path"] for e in c.get(API).json()["endpoints"]}
        assert c.post(f"{API}/scan-repo", json={"repo": "a/b"}).status_code == 404


def test_rate_limiter_window_slides():
    clock = Clock()
    limiter = RateLimiter(2, 60, clock)
    limiter.record("k")
    clock.now += 30
    limiter.record("k")
    assert limiter.retry_after("k") == pytest.approx(30)
    clock.now += 31
    assert limiter.retry_after("k") == 0


def test_client_key_prefers_cloudflare_then_peer():
    assert client_key({"cf-connecting-ip": "198.51.100.1"}, "10.0.0.1") == "198.51.100.1"
    assert client_key({}, "10.0.0.1") == "10.0.0.1"
    assert client_key({}, None) == "unknown"


def test_default_scanner_combines_fetch_and_scan(monkeypatch):
    import sys
    import types

    from foothold import repo_api

    fake = types.ModuleType("foothold.repo_scan")
    seen = {}

    def fetch_workflows(repo, token=None):
        seen["fetch"] = (repo, token)
        return {
            "files": {".github/workflows/ci.yml": "on: push\n"},
            "sha": "deadbeef",
            "default_branch": "main",
            "fork": False,
        }

    def scan_workflows(repo, files, sha=None):
        seen["scan"] = (repo, sorted(files), sha)
        return {"findings": []}

    fake.fetch_workflows, fake.scan_workflows = fetch_workflows, scan_workflows
    monkeypatch.setitem(sys.modules, "foothold.repo_scan", fake)
    out = repo_api.default_scanner("octo/repo", "tok")
    assert seen == {
        "fetch": ("octo/repo", "tok"),
        "scan": ("octo/repo", [".github/workflows/ci.yml"], "deadbeef"),
    }
    assert out["sha"] == "deadbeef" and out["default_branch"] == "main"
    assert out["workflow_files"] == [".github/workflows/ci.yml"] and out["fork"] is False


def test_cli_builds_the_service_from_the_environment(monkeypatch):
    import argparse
    import importlib.util

    from foothold import cli

    monkeypatch.setenv("GITHUB_TOKEN", "env-token")
    monkeypatch.setenv("FOOTHOLD_FEATURED_REPOS", "octo/one octo/two")
    args = argparse.Namespace(repo_scan=True, featured_repo=["PDGamerSG/foothold"])
    real = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, *a: object() if name == "foothold.repo_scan" else real(name, *a),
    )
    service = cli._repo_service(args)
    assert service.token == "env-token"
    assert service.featured == ("PDGamerSG/foothold", "octo/one", "octo/two")
    assert cli._repo_service(argparse.Namespace(repo_scan=False, featured_repo=None)) is None
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: None)
    assert cli._repo_service(args) is None  # without foothold.repo_scan the endpoint stays off


def test_default_scanner_refuses_a_private_repository(monkeypatch):
    import sys
    import types

    from foothold import repo_api

    fake = types.ModuleType("foothold.repo_scan")
    fake.RepoScanError = RepoScanError
    fake.fetch_workflows = lambda repo, token=None: {"files": {}, "sha": "x", "private": True}
    fake.scan_workflows = lambda *a, **k: pytest.fail("a private repository must not be scanned")
    monkeypatch.setitem(sys.modules, "foothold.repo_scan", fake)
    with pytest.raises(RepoScanError) as err:
        repo_api.default_scanner("octo/secret", "tok")
    assert err.value.code == "private_or_missing"


def test_the_real_repo_scan_module_matches_the_interface():
    import inspect

    repo_scan = pytest.importorskip("foothold.repo_scan")
    assert list(inspect.signature(repo_scan.fetch_workflows).parameters)[:2] == ["repo", "token"]
    assert list(inspect.signature(repo_scan.scan_workflows).parameters)[:3] == [
        "repo",
        "files",
        "sha",
    ]
    err = repo_scan.RepoScanError("not_found", "gone")
    assert err.code == "not_found"
