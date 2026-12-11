"""Workflow checks that need only a workflow file, with the file and line of each.

These are the single-file warnings `foothold repo` lists next to its routes. They follow
the audits of zizmor and poutine where the same weakness is known, so a team that already
runs one of those tools recognises them. Each check is one weakness in one place: whether
it matters depends on what the job holds, which the routes answer.

Rules (id: what it finds):
- insecure-commands: ACTIONS_ALLOW_UNSECURE_COMMANDS turns `::set-env` and `::add-path` back on.
- hardcoded-container-credentials: a registry password written into the workflow.
- unpinned-image: a container, service or docker:// step image not pinned by digest.
- github-env: a job an outsider can start writes to GITHUB_ENV or GITHUB_PATH.
- bot-conditions: `github.actor == '...[bot]'` decides whether an outsider-started job runs.
- unsound-condition: an `if:` with text outside its one expression is always true.
- unsound-contains: `contains('a b', github.ref)` matches substrings, not items.
- artipacked: a checkout that keeps its token, then an upload of the whole workspace.
- excessive-permissions: `permissions: write-all`.
- secrets-inherit: a reusable workflow call that hands over every secret.
- overprovisioned-secrets: `toJSON(secrets)` puts every secret in one value.
- unredacted-secrets: `fromJSON(secrets.X)` fields are not masked in logs.
- use-trusted-publishing: a package published with a long-lived registry token.
- debug-enabled: runner or step debug logging switched on in the workflow.
- github-app: a GitHub App token for every repository of the installation, or never revoked.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from foothold.scouts.github import _triggers
from foothold.sourcemap import pointer

# Triggers that run in the base repository's context but that a user without write
# access can fire (same set as scouts/github.py UNTRUSTED_TRIGGERS).
OUTSIDER_STARTED = {
    "pull_request_target",
    "workflow_run",
    "issue_comment",
    "issues",
    "discussion",
    "discussion_comment",
}
TRUE = {"true", "1", "yes"}
GITHUB_ENV = re.compile(r"(\$\{?|\$env:)GITHUB_(ENV|PATH)\b")
BOT_ACTOR = re.compile(r"github\.(actor|triggering_actor)\s*==\s*'[^']*\[bot\]'")
CONTAINS_LITERAL = re.compile(
    r"contains\(\s*'([^']*[\s,][^']*)'\s*,\s*(github|env|inputs|vars)\.[A-Za-z_.]+\s*\)"
)
WORKSPACE_PATH = re.compile(
    r"^(\.|\./|\.\./?|\$\{\{\s*github\.workspace\s*\}\}/?)$|(^|/)\.git(/|$)"
)
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")
# Publishing with a token where the registry accepts OIDC trusted publishing instead.
PUBLISH_RUN = (
    (re.compile(r"\btwine\s+upload\b"), ("TWINE_PASSWORD",), "PyPI"),
    (
        re.compile(r"\b(npm|pnpm|yarn)\s+(publish|npm\s+publish)\b"),
        ("NODE_AUTH_TOKEN", "NPM_TOKEN"),
        "npm",
    ),
    (re.compile(r"\bcargo\s+publish\b"), ("CARGO_REGISTRY_TOKEN", "--token"), "crates.io"),
    (re.compile(r"\bgem\s+push\b"), ("GEM_HOST_API_KEY",), "RubyGems"),
)
PYPI_ACTION = "pypa/gh-action-pypi-publish"
APP_TOKEN_ACTIONS = {"actions/create-github-app-token", "tibdex/github-app-token"}
# Build tools that run code from the files they are given ("living off the pipeline"):
# after a pull request's head is checked out, these run the pull request's own scripts.
BUILD_TOOLS = re.compile(
    r"\b(npm\s+(ci|install|i|run|test)|yarn(\s+(install|build|test|run))?|pnpm\s+(i|install|run)"
    r"|pip\s+install|poetry\s+install|uv\s+(sync|run)|make|mvn|gradle|\./gradlew"
    r"|cargo\s+(build|test|run)|go\s+(generate|run|test|build)|bundle\s+(install|exec)|rake"
    r"|python\s+setup\.py|tox|nox|pre-commit\s+run|docker\s+build|composer\s+install"
    r"|dotnet\s+(build|restore|test))\b"
)
UPLOAD_ACTION = "actions/upload-artifact"
CHECKOUT_ACTION = "actions/checkout"


def build_after(job: dict, step_ptr: str) -> str | None:
    """The first build command a step after step_ptr runs, if any: after an untrusted
    checkout, that command runs the pull request's own code."""
    steps = job.get("steps") or []
    try:
        start = int(step_ptr.rsplit("/", 1)[-1]) + 1
    except ValueError:
        return None
    for step in steps[start:]:
        m = BUILD_TOOLS.search(str((step or {}).get("run") or ""))
        if m:
            return m.group(0)
    return None


def official_image(image: str) -> bool:
    """A Docker official image (library/), kept by Docker rather than a third party."""
    name = image_name(image)
    return "/" not in name or name.startswith(("docker.io/library/", "library/"))


@dataclass
class Hit:
    id: str
    severity: str  # high, medium, low
    title: str
    pointer: str
    detail: str


def _truthy(v: Any) -> bool:
    return str(v).strip().lower() in TRUE


def _env_hits(env: Any, ptr: str, outsider: bool) -> list[Hit]:
    out = []
    if not isinstance(env, dict):
        return out
    if _truthy(env.get("ACTIONS_ALLOW_UNSECURE_COMMANDS")):
        out.append(
            Hit(
                "insecure-commands",
                "high" if outsider else "medium",
                "Deprecated workflow commands are switched back on",
                ptr + "/ACTIONS_ALLOW_UNSECURE_COMMANDS",
                "any text the job prints, including a pull request title or a log line from a "
                "dependency, can set environment variables and PATH with ::set-env and ::add-path",
            )
        )
    for key in ("ACTIONS_STEP_DEBUG", "ACTIONS_RUNNER_DEBUG"):
        if _truthy(env.get(key)):
            out.append(
                Hit(
                    "debug-enabled",
                    "low",
                    "Debug logging is switched on in the workflow",
                    ptr + "/" + key,
                    f"{key} writes extra detail, including environment values, to logs that "
                    "anyone can read in a public repository",
                )
            )
    return out


def images(job: dict, jptr: str) -> list[tuple[str, str]]:
    """Every container image the job runs: (image, pointer)."""
    out: list[tuple[str, str]] = []
    container = job.get("container")
    if isinstance(container, str):
        out.append((container, jptr + "/container"))
    elif isinstance(container, dict) and container.get("image"):
        out.append((str(container["image"]), jptr + "/container/image"))
    for name, svc in (job.get("services") or {}).items():
        if isinstance(svc, dict) and svc.get("image"):
            out.append((str(svc["image"]), jptr + pointer("services", name, "image")))
    for i, step in enumerate(job.get("steps") or []):
        uses = str((step or {}).get("uses") or "")
        if uses.startswith("docker://"):
            out.append((uses.removeprefix("docker://"), jptr + pointer("steps", i, "uses")))
    return [(img, p) for img, p in out if img and "${{" not in img]


def image_pinned(image: str) -> bool:
    return bool(DIGEST.search(image))


def image_name(image: str) -> str:
    """Image without tag or digest: what its publisher controls."""
    name = image.split("@", 1)[0]
    last = name.rsplit("/", 1)[-1]
    if ":" in last:
        name = name[: len(name) - len(last)] + last.split(":", 1)[0]
    return name


def _image_hits(job: dict, jptr: str) -> list[Hit]:
    out = []
    for image, ptr in images(job, jptr):
        if image_pinned(image):
            continue
        last = image.rsplit("/", 1)[-1]
        floating = ":" not in last or last.endswith(":latest")
        out.append(
            Hit(
                "unpinned-image",
                "medium" if floating else "low",
                "Container image not pinned by digest",
                ptr,
                f"{image}: whoever publishes {image_name(image)} decides what runs here"
                + ("; no tag means latest" if ":" not in last else ""),
            )
        )
    return out


def _credential_hits(job: dict, jptr: str) -> list[Hit]:
    out = []
    places = []
    container = job.get("container")
    if isinstance(container, dict):
        places.append((container.get("credentials"), jptr + "/container/credentials"))
    for name, svc in (job.get("services") or {}).items():
        if isinstance(svc, dict):
            places.append((svc.get("credentials"), jptr + pointer("services", name, "credentials")))
    for creds, ptr in places:
        if not isinstance(creds, dict):
            continue
        password = creds.get("password")
        if password and "${{" not in str(password):
            out.append(
                Hit(
                    "hardcoded-container-credentials",
                    "high",
                    "Registry password written into the workflow",
                    ptr + "/password",
                    "anyone who can read the workflow file can log in to that registry",
                )
            )
    return out


def _conditions(job: dict, jptr: str) -> list[tuple[str, str]]:
    out = []
    if "if" in job:
        out.append((job["if"], jptr + "/if"))
    for i, step in enumerate(job.get("steps") or []):
        if isinstance(step, dict) and "if" in step:
            out.append((step["if"], jptr + pointer("steps", i, "if")))
    return [(v, p) for v, p in out if isinstance(v, str)]


def _condition_hits(job: dict, jptr: str, outsider: bool) -> list[Hit]:
    out = []
    for cond, ptr in _conditions(job, jptr):
        # Only spaces are trimmed: a block scalar's trailing newline is part of the value.
        stripped = cond.strip(" ")
        if "${{" in stripped and not (
            stripped.startswith("${{") and stripped.endswith("}}") and stripped.count("${{") == 1
        ):
            out.append(
                Hit(
                    "unsound-condition",
                    "medium",
                    "Condition is always true",
                    ptr,
                    "text outside the one ${{ }} expression makes the condition a non-empty "
                    "string, which counts as true whatever the expression says",
                )
            )
        if outsider and BOT_ACTOR.search(cond):
            out.append(
                Hit(
                    "bot-conditions",
                    "high",
                    "Bot check that an outsider can satisfy",
                    ptr,
                    "github.actor is whoever caused the latest event: a bot that rebases or "
                    "comments on an outsider's pull request passes this check; compare "
                    "github.event.pull_request.user.login instead",
                )
            )
        m = CONTAINS_LITERAL.search(cond)
        if m:
            out.append(
                Hit(
                    "unsound-contains",
                    "medium",
                    "contains() on a string matches any substring",
                    ptr,
                    f"contains('{m.group(1)}', ...) is true for any substring of that text, "
                    "such as a branch named after part of it; use fromJSON('[...]') for a list",
                )
            )
    return out


def _step_hits(job: dict, jptr: str, outsider: bool) -> list[Hit]:
    out = []
    keeps_token = False
    for i, step in enumerate(job.get("steps") or []):
        step = step or {}
        sptr = jptr + pointer("steps", i)
        uses = str(step.get("uses") or "").split("@", 1)[0].lower()
        with_ = step.get("with") or {}
        run = str(step.get("run") or "")
        env = step.get("env") or {}
        out.extend(_env_hits(env, sptr + "/env", outsider))
        if (
            uses == CHECKOUT_ACTION
            and str(with_.get("persist-credentials", "true")).lower() != "false"
        ):
            keeps_token = True
        if uses == UPLOAD_ACTION and keeps_token:
            paths = [p.strip() for p in str(with_.get("path") or "").splitlines() if p.strip()]
            if any(WORKSPACE_PATH.search(p) for p in paths):
                out.append(
                    Hit(
                        "artipacked",
                        "medium",
                        "Uploads the checkout with its token",
                        sptr + "/with/path",
                        "actions/checkout keeps the GITHUB_TOKEN in .git/config unless "
                        "persist-credentials is false, and this upload includes it; anyone who "
                        "can download the artifact can use the token while the run lasts",
                    )
                )
        if outsider and run and GITHUB_ENV.search(run):
            out.append(
                Hit(
                    "github-env",
                    "high",
                    "Writes to GITHUB_ENV or GITHUB_PATH in a job an outsider can start",
                    sptr + "/run",
                    "a value an outsider controls becomes an environment variable (such as "
                    "LD_PRELOAD or NODE_OPTIONS) or a PATH entry for every later step",
                )
            )
        if uses in APP_TOKEN_ACTIONS:
            out.extend(_app_token_hits(with_, sptr))
        if uses == PYPI_ACTION and with_.get("password"):
            out.append(_publish_hit("PyPI", sptr + "/with/password"))
        for pattern, tokens, registry in PUBLISH_RUN:
            if run and pattern.search(run):
                text = run + " " + " ".join(str(k) for k in env)
                if any(t in text for t in tokens):
                    out.append(_publish_hit(registry, sptr + "/run"))
        text = run + " " + " ".join(str(v) for v in with_.values())
        if "fromJSON(secrets." in text.replace(" ", ""):
            out.append(
                Hit(
                    "unredacted-secrets",
                    "medium",
                    "Secret parsed as JSON",
                    sptr,
                    "fields read from fromJSON(secrets.X) are new values, which the runner "
                    "does not mask in logs",
                )
            )
    return out


def _app_token_hits(with_: dict, sptr: str) -> list[Hit]:
    out = []
    if with_.get("owner") and not with_.get("repositories"):
        out.append(
            Hit(
                "github-app",
                "medium",
                "GitHub App token for every repository of the installation",
                sptr + "/with/owner",
                "with owner: and no repositories:, the token reaches every repository the app "
                "is installed on; name the repositories this job needs",
            )
        )
    if str(with_.get("skip-token-revoke", "")).lower() == "true":
        out.append(
            Hit(
                "github-app",
                "medium",
                "GitHub App token outlives the job",
                sptr + "/with/skip-token-revoke",
                "skip-token-revoke keeps the token valid for up to an hour after the job ends",
            )
        )
    return out


def _publish_hit(registry: str, ptr: str) -> Hit:
    return Hit(
        "use-trusted-publishing",
        "low",
        f"Publishes to {registry} with a long-lived token",
        ptr,
        f"{registry} accepts OIDC trusted publishing, which leaves no token in the "
        "repository's secrets to steal",
    )


def job_checks(wf: dict, job_id: str, job: dict) -> list[Hit]:
    """Single-file checks for one job of one workflow (wf is the whole workflow)."""
    jptr = pointer("jobs", job_id)
    triggers = set(_triggers(wf.get("on")))
    outsider = bool(triggers & OUTSIDER_STARTED)
    out: list[Hit] = []
    out.extend(_env_hits(job.get("env"), jptr + "/env", outsider))
    out.extend(_image_hits(job, jptr))
    out.extend(_credential_hits(job, jptr))
    out.extend(_condition_hits(job, jptr, outsider))
    out.extend(_step_hits(job, jptr, outsider))
    if job.get("permissions") == "write-all":
        out.append(_write_all(jptr + "/permissions"))
    if job.get("secrets") == "inherit":
        out.append(
            Hit(
                "secrets-inherit",
                "medium",
                "Reusable workflow gets every secret",
                jptr + "/secrets",
                "secrets: inherit hands every repository and organisation secret to the called "
                "workflow; pass the ones it needs by name",
            )
        )
    body = repr(job).replace(" ", "")
    if "toJSON(secrets)" in body:
        out.append(
            Hit(
                "overprovisioned-secrets",
                "medium",
                "Every secret in one value",
                jptr,
                "toJSON(secrets) loads every secret the job can see into memory, so code in any "
                "step can read all of them",
            )
        )
    return out


def workflow_checks(wf: dict) -> list[Hit]:
    """Checks on the workflow as a whole, outside its jobs."""
    outsider = bool(set(_triggers(wf.get("on"))) & OUTSIDER_STARTED)
    out = _env_hits(wf.get("env"), "/env", outsider)
    if wf.get("permissions") == "write-all":
        out.append(_write_all("/permissions"))
    return out


def _write_all(ptr: str) -> Hit:
    return Hit(
        "excessive-permissions",
        "medium",
        "GITHUB_TOKEN can write everything",
        ptr,
        "write-all gives the token write access to code, releases, packages and settings "
        "it can reach; list the scopes the job needs",
    )
