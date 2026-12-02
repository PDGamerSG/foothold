"""Resolve a GitHub Action tag or branch to the commit it points to right now."""

from __future__ import annotations

import re
import subprocess

_SHA = re.compile(r"^[0-9a-f]{40}$")


def resolve_sha(name: str, ref: str, timeout: float = 20.0) -> str | None:
    """Commit SHA for `uses: name@ref`, or None if it cannot be resolved.

    This asks github.com through `git ls-remote`, so it needs network access. A
    peeled annotated tag (refs/tags/v1^{}) wins over the tag object itself.
    """
    repo = "/".join(name.split("/")[:2])
    wanted = [f"refs/tags/{ref}^{{}}", f"refs/tags/{ref}", f"refs/heads/{ref}"]
    try:
        out = subprocess.run(
            ["git", "ls-remote", f"https://github.com/{repo}", *wanted[1:]],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    found = {}
    for line in out.splitlines():
        sha, _, name_ = line.partition("\t")
        if _SHA.match(sha):
            found[name_.strip()] = sha
    return next((found[w] for w in wanted if w in found), None)
