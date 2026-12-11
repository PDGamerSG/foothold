"""Routes between jobs of one repository, for `foothold repo`.

A job an outsider runs code in rarely holds the secret worth stealing itself. These rules join
it to the jobs that do, through what the jobs share:

- PV-001 cache: a job that runs in the default branch's context (pull_request_target, issues,
  issue_comment, workflow_run, discussion) can write any entry of the default branch's cache with
  the runner's token, and every branch reads that cache. A job that restores a cache can then run
  what the outsider left there. Whether the poisoned entry's key matches is not decided from the
  files, so the hop is `unknown`.
- PV-002 push: a job whose GITHUB_TOKEN can write contents can push code to the default branch.
  A push made with that token starts no workflow, but the next run of any job on the default
  branch runs the pushed code. Branch protection is a repository setting, so the hop is
  `unknown`.
- PV-003 runner: a self-hosted runner that is not ephemeral keeps files and processes between
  jobs, so code from one job can run in the next job on the same runner (`unknown`: ephemeral
  runners are configured outside the files).
- PV-004 fork pull request on a self-hosted runner: under `pull_request`, a fork's code runs on
  the runner. First-time contributors need approval by default, a repository setting, so the
  hop is `unknown`.
- PV-005 publishing: a job that publishes a package or image holds what every downstream user
  installs, so the registry is a crown jewel.

Ideas from zizmor (cache-poisoning), Gato-X (cache and runner pivots), poutine
(pr_runs_on_self_hosted) and BloodHound GitHound (GH_CanInterceptJob).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from foothold.model import Evidence, Graph
from foothold.sourcemap import SourceDoc, pointer

DEFAULT_BRANCH_CONTEXT = {
    "pull_request_target",
    "issues",
    "issue_comment",
    "workflow_run",
    "discussion",
    "discussion_comment",
}
# Actions that restore a cache, and the input that turns caching on (None: always on).
CACHE_ACTIONS: dict[str, tuple[str | None, set[str]]] = {
    "actions/cache": (None, set()),
    "actions/cache/restore": (None, set()),
    "swatinem/rust-cache": (None, set()),
    "gradle/actions/setup-gradle": (None, set()),
    "mozilla-actions/sccache-action": (None, set()),
    "actions/setup-go": ("cache", {"false"}),  # on unless cache: false
    "actions/setup-node": ("cache", set()),
    "actions/setup-python": ("cache", set()),
    "actions/setup-java": ("cache", set()),
    "actions/setup-dotnet": ("cache", set()),
    "ruby/setup-ruby": ("bundler-cache", set()),
    "astral-sh/setup-uv": ("enable-cache", {"false"}),
}
PUBLISH_ACTIONS = {
    "pypa/gh-action-pypi-publish": "PyPI",
    "docker/build-push-action": "a container registry",
    "goreleaser/goreleaser-action": "release artifacts",
    "rubygems/release-gem": "RubyGems",
}
PUBLISH_RUN = (
    (re.compile(r"\btwine\s+upload\b"), "PyPI"),
    (re.compile(r"\b(uv|poetry|hatch|flit)\s+publish\b"), "PyPI"),
    (re.compile(r"\b(npm|pnpm)\s+publish\b|\byarn\s+(npm\s+)?publish\b"), "npm"),
    (re.compile(r"\bcargo\s+publish\b"), "crates.io"),
    (re.compile(r"\bgem\s+push\b"), "RubyGems"),
    (
        re.compile(r"\bdocker\s+push\b|\bdocker\s+buildx\s+build\b[^\n]*--push\b"),
        "a container registry",
    ),
)


@dataclass
class JobCtx:
    """What the pivot rules need to know about one job of the repository."""

    key: str
    ref: tuple[str, str]
    name: str
    doc: SourceDoc
    jptr: str
    data: dict
    triggers: dict
    outsider: bool  # an outsider runs code in it (reachable)
    write_scopes: list[str] = field(default_factory=list)
    runner: tuple[str, str] | None = None  # the self-hosted runner node it runs on
    runs_on: list[str] = field(default_factory=list)

    def ev(self, ptr: str, text: str) -> Evidence:
        return Evidence(self.doc.path, ptr, text, self.doc.line(ptr))


def cache_step(data: dict, jptr: str) -> tuple[str, str] | None:
    """(pointer, action) of the first step that restores a cache, if any."""
    for i, step in enumerate(data.get("steps") or []):
        step = step or {}
        uses = str(step.get("uses") or "").split("@", 1)[0].lower()
        with_: dict[str, Any] = step.get("with") or {}
        ptr = jptr + pointer("steps", i)
        if uses in CACHE_ACTIONS:
            key, off = CACHE_ACTIONS[uses]
            if key is None:
                return ptr + "/uses", uses
            value = str(with_.get(key, "")).strip().lower()
            if off and value not in off:  # on by default
                return ptr + "/uses", uses
            if not off and value not in ("", "false"):
                return ptr + "/with/" + key, uses
        if uses == "docker/build-push-action" and "type=gha" in str(with_.get("cache-from", "")):
            return ptr + "/with/cache-from", uses
    return None


def publishes(data: dict, jptr: str) -> list[tuple[str, str]]:
    """(registry, pointer) for every step that publishes a package or an image."""
    out = []
    for i, step in enumerate(data.get("steps") or []):
        step = step or {}
        uses = str(step.get("uses") or "").split("@", 1)[0].lower()
        ptr = jptr + pointer("steps", i)
        with_ = step.get("with") or {}
        if uses in PUBLISH_ACTIONS:
            if uses == "docker/build-push-action" and str(with_.get("push", "")).lower() != "true":
                continue
            out.append((PUBLISH_ACTIONS[uses], ptr + "/uses"))
        run = str(step.get("run") or "")
        for pattern, registry in PUBLISH_RUN:
            if pattern.search(run):
                out.append((registry, ptr + "/run"))
                break
    return out


@dataclass
class Hit:
    id: str
    severity: str
    title: str
    job: str
    file: str
    line: int | None
    detail: str


def add(g: Graph, repo: str, jobs: list[JobCtx], anyone: tuple[str, str]) -> list[Hit]:
    """Add the pivot edges and package crown jewels; return the checks they raise."""
    hits: list[Hit] = []
    writers = [j for j in jobs if j.outsider and set(j.triggers) & DEFAULT_BRANCH_CONTEXT]
    pushers = [j for j in jobs if j.outsider and {"contents", "all"} & set(j.write_scopes)]

    # PV-005: what a job publishes is a crown jewel.
    for j in jobs:
        for registry, ptr in publishes(j.data, j.jptr):
            pref = g.add_node(
                "Resource",
                f"package:{repo}:{registry}",
                name=f"packages published to {registry}",
                layer="data",
                crown_jewel=True,
                kind="package",
            )
            g.add_edge(
                "ALLOWED",
                j.ref,
                pref,
                evidence=[j.ev(ptr, f"publishes to {registry}")],
                actions=["publish"],
            )

    # PV-001: cache poisoning.
    for j in jobs:
        step = cache_step(j.data, j.jptr)
        if step is None:
            continue
        ptr, action = step
        for w in writers:
            if w.key == j.key:
                continue
            g.add_edge(
                "CAN_RUN_CODE_IN",
                w.ref,
                j.ref,
                verdict="unknown",
                discriminator="cache",
                evidence=[
                    w.ev(w.jptr, f"{w.name} runs outsider code with the default branch's cache"),
                    j.ev(ptr, f"{action} restores a cache"),
                ],
                detail="poisons the cache this job restores (if the entry's key matches)",
            )
        if writers and j.key not in {w.key for w in writers}:
            names = ", ".join(sorted(w.name for w in writers))
            hits.append(
                Hit(
                    "cache-poisoning",
                    "high",
                    "Restores a cache that outsider-run jobs can write",
                    j.name,
                    j.doc.path,
                    j.doc.line(ptr),
                    f"{names} run outsider code in the default branch's context, where the "
                    f"runner's token can write any cache entry; {action} here can restore one",
                )
            )

    # PV-002: a write token pushes code that the next default-branch run executes.
    for p in pushers:
        for j in jobs:
            if j.key == p.key or set(j.triggers) <= {"pull_request"}:
                continue
            g.add_edge(
                "CAN_RUN_CODE_IN",
                p.ref,
                j.ref,
                verdict="unknown",
                discriminator="push",
                evidence=[p.ev(p.jptr + "/permissions", "GITHUB_TOKEN contents: write")],
                detail="pushes code to the default branch, which this job runs next time "
                "(branch protection is not in the files)",
            )
        hits.append(
            Hit(
                "outsider-can-push",
                "high",
                "Outsider-run job can push to the repository",
                p.name,
                p.doc.path,
                p.doc.line(p.jptr),
                "its GITHUB_TOKEN has contents: write, so code an outsider runs here can push to "
                "the default branch unless branch protection stops the token",
            )
        )

    # PV-003: jobs that share a self-hosted runner.
    on_runner: dict[tuple[str, str], list[JobCtx]] = {}
    for j in jobs:
        if j.runner:
            on_runner.setdefault(j.runner, []).append(j)
    for runner, members in on_runner.items():
        if len(members) < 2:
            continue
        for j in members:
            g.add_edge(
                "CAN_RUN_CODE_IN",
                runner,
                j.ref,
                verdict="unknown",
                discriminator="runner",
                evidence=[j.ev(j.jptr + "/runs-on", f"runs-on: {', '.join(j.runs_on)}")],
                detail="runs on a self-hosted runner other jobs use; a runner that is not "
                "ephemeral keeps what an earlier job left",
            )

    # PV-004: a fork's pull request on a self-hosted runner.
    for j in jobs:
        if j.runner and "pull_request" in j.triggers:
            g.add_edge(
                "CAN_RUN_CODE_IN",
                anyone,
                j.ref,
                verdict="unknown",
                discriminator="fork-pr",
                evidence=[j.ev(j.jptr + "/runs-on", "pull_request on a self-hosted runner")],
                detail="a fork's pull request runs its code on this runner; first-time "
                "contributors need approval by default (a repository setting)",
            )
            hits.append(
                Hit(
                    "pr-runs-on-self-hosted",
                    "high",
                    "Fork pull requests run on a self-hosted runner",
                    j.name,
                    j.doc.path,
                    j.doc.line(j.jptr + "/runs-on"),
                    "under pull_request a fork's code runs on a machine you keep; use a "
                    "GitHub-hosted runner for pull requests",
                )
            )
    return hits
