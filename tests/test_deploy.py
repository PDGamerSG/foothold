"""The hosted query image (deploy/query) stays in step with the code it serves."""

import re
import subprocess
import tomllib

import yaml
from conftest import ROOT

DEPLOY = ROOT / "deploy" / "query"
DOCKERFILE = (DEPLOY / "Dockerfile").read_text()
START = (DEPLOY / "start.sh").read_text()
CADDY = (DEPLOY / "Caddyfile").read_text()
IGNORE = (ROOT / ".dockerignore").read_text().split()


def _render_service(name: str) -> dict:
    blueprint = yaml.safe_load((ROOT / "render.yaml").read_text())
    return next(s for s in blueprint["services"] if s["name"] == name)


def test_relate_cli_pin_matches_the_python_package():
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    pinned = next(d for d in deps if d.startswith("relate-db=="))
    arg = re.search(r"^ARG RELATE_VERSION=(\S+)$", DOCKERFILE, re.M)
    assert arg and pinned == f"relate-db=={arg.group(1)}"


def test_image_installs_foothold_from_the_lock_with_the_api_extra():
    assert "uv sync --frozen --no-dev --extra api" in DOCKERFILE
    extras = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert "api" in extras["optional-dependencies"]
    for src in ("pyproject.toml", "uv.lock", "README.md", "src"):
        assert re.search(rf"^COPY .*\b{re.escape(src)}\b", DOCKERFILE, re.M), src


def test_every_copied_path_gets_through_dockerignore():
    copied = [
        "deploy/query/",
        "stores/acme.rl",
        "stores/acme-history.rl",
        "stores/repos.rl",
        "fixtures/acme/",
        "src/",
        "pyproject.toml",
        "uv.lock",
        "README.md",
        "LICENSE",
        "NOTICE",
    ]
    assert IGNORE[IGNORE.index("*") :].count("*") == 1
    for path in copied:
        assert f"!{path}" in IGNORE, path
        assert (ROOT / path.rstrip("/")).exists(), path


def _relate_serves() -> dict[str, tuple[str, str]]:
    """Each relate serve in start.sh: its store variable and its HTTP and MCP ports."""
    found = re.findall(
        r'^keep relate serve --database "\$(\w+)" --read-only \\\n\s+--host 127\.0\.0\.1 '
        r"--http (\d+) --mcp (\d+)",
        START,
        re.M,
    )
    return {store: (http, mcp) for store, http, mcp in found}


def test_start_script_serves_every_store_read_only_on_the_ports_caddy_uses():
    serves = _relate_serves()
    assert set(serves) == {"store", "repos"}
    assert len(re.findall(r"^keep relate serve ", START, re.M)) == 2
    http, mcp = serves["store"]
    repos_http, repos_mcp = serves["repos"]
    assert len({http, mcp, repos_http, repos_mcp}) == 4
    assert 'repos="${FOOTHOLD_REPOS_STORE:-/srv/foothold/repos.rl}"' in START
    api = re.search(r"foothold api .*?--port (\d+)", START, re.S).group(1)
    assert 'foothold api "$store"' in START and '--input "$input"' in START
    assert "--repo-scan" in START
    assert '"${origins[@]}"' in START and '"${hosts[@]}"' in START
    assert "--host 127.0.0.1" in START
    handles = dict(re.findall(r"handle (\S+) \{.*?reverse_proxy 127\.0\.0\.1:(\d+)", CADDY, re.S))
    assert handles["/mcp"] == mcp
    assert handles["@foothold"] == api
    assert handles["@repos_mcp"] == repos_mcp
    assert handles["@repos"] == repos_http
    assert "@foothold path /api/* /foothold/*" in CADDY
    assert "@repos_mcp path /repos/mcp" in CADDY
    assert "@repos path /repos/db/*" in CADDY
    assert CADDY.count("uri strip_prefix /repos") == 2
    # /repos/mcp is matched before the rest of /repos (named matchers keep their order).
    assert CADDY.index("handle @repos_mcp") < CADDY.index("handle @repos {")
    assert re.search(rf"handle \{{.*?reverse_proxy 127\.0\.0\.1:{http}", CADDY, re.S)


def test_both_relate_serves_share_the_limits_that_fit_the_instance():
    limits = re.search(r"limits=\((.*?)\)", START, re.S).group(1).split()
    flags = dict(zip(limits[::2], limits[1::2], strict=True))
    assert flags["--query-timeout-max-secs"] == "10"
    assert flags["--max-traversal-depth"] == "12"
    assert flags["--expression-memory-limit"] == "64mb"
    # Two pools of 128 MiB keep the worst case where one pool of 256 MiB was.
    assert flags["--concurrent-logical-workspace-limit"] == "128mb"
    assert START.count('"${limits[@]}"') == 2


def test_relate_serve_restarts_alone_and_goes_first_when_memory_runs_out():
    """One statement can outgrow the instance; the kernel stops relate serve, not the
    container's other processes, and keep starts it again."""
    assert re.search(r"^keep relate serve ", START, re.M)
    assert not re.search(r"^relate serve ", START, re.M)
    assert re.search(r"^foothold api ", START, re.M)
    assert re.search(r"^caddy run ", START, re.M)
    keep = re.search(r"^keep\(\) \{\n(.*?)\n\}", START, re.M | re.S).group(1)
    assert "echo 1000 2>/dev/null >/proc/self/oom_score_adj" in keep
    assert 'exec "$@"' in keep and "while true" in keep
    assert "wait -n" in START
    assert "kill 0" in START


def test_keep_runs_a_stopped_command_again(tmp_path):
    keep = re.search(r"^keep\(\) \{\n.*?\n\}", START, re.M | re.S).group(0)
    runs = tmp_path / "runs"
    script = "\n".join(
        [
            "set -euo pipefail",
            keep,
            f"keep sh -c 'echo run >> \"$0\"' {runs} &",
            "sleep 2.5",
            "kill %1",
        ]
    )
    subprocess.run(["bash", "-c", script], check=True, capture_output=True, timeout=10)
    assert runs.read_text().count("run") >= 2


def test_every_route_limits_request_bodies():
    # handle_errors answers a failed request: it receives no body of its own.
    blocks = re.findall(r"handle(?!_errors)[^{]*\{(.*?)\n\t\}", CADDY, re.S)
    assert len(blocks) == 5
    assert all("max_size" in b for b in blocks)


def test_render_rebuilds_the_query_service_when_its_inputs_change():
    service = _render_service("foothold-query")
    paths = service["buildFilter"]["paths"]
    for needed in (
        "deploy/query/**",
        "stores/acme.rl",
        "stores/acme-history.rl",
        "stores/repos.rl",
        "fixtures/acme/**",
        "src/**",
        "pyproject.toml",
        "uv.lock",
        ".dockerignore",
    ):
        assert needed in paths, needed
    env = {e["key"]: e.get("value") for e in service["envVars"]}
    hosts = env["FOOTHOLD_HOSTS"].split()
    assert "foothold-query.onrender.com" in hosts
    origins = env["FOOTHOLD_ORIGINS"].split()
    assert "https://foothold-demo.onrender.com" in origins
    token = next(e for e in service["envVars"] if e["key"] == "GITHUB_TOKEN")
    assert token.get("sync") is False and "value" not in token  # never committed


def test_image_defaults_match_the_blueprint_env():
    """Render does not always apply env vars added to render.yaml to an existing service,
    so the image carries the same values as defaults."""
    service = _render_service("foothold-query")
    env = {e["key"]: e.get("value") for e in service["envVars"]}
    for key in ("FOOTHOLD_HOSTS", "FOOTHOLD_FEATURED_REPOS"):
        default = re.search(rf'{key}=("[^"]*"|\S+)', DOCKERFILE)
        assert default, key
        assert default.group(1).strip('"').split() == env[key].split(), key


def test_relate_restarts_do_not_fail_other_queries():
    """The watchdog restarts a relate serve that outgrows its memory: Caddy retries the
    connection while it restarts, and answers the stopped statement with a JSON error."""
    proxies = re.findall(r"reverse_proxy 127\.0\.0\.1:(\d+) \{\s*import restart_retry\s*\}", CADDY)
    assert sorted(proxies) == ["7474", "7475", "7477", "7478"]
    assert re.search(r"\(restart_retry\) \{\s*lb_try_duration 5s", CADDY)
    errors = CADDY[CADDY.index("handle_errors 502") :]
    assert "Foothold.StatementStopped" in errors and "application/json" in errors
