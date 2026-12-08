"""Scanning a public GitHub repository from `foothold api`.

`POST /api/v1/scan-repo {"repo": "owner/name"}` fetches the repository's public workflow
files through `foothold.repo_scan` and scans them. This is the one part of the API that
reaches the network (api.github.com only), so it is off unless the server is started
with it, and it is bounded three ways: a per-client and a whole-service rate limit, a
ten-minute cache per repository, and the same one-at-a-time limit as the edit checks.
The GitHub token, if any, comes from the server's environment and is never returned.
"""

from __future__ import annotations

import importlib
import math
import re
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

REPO_RE = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")

# RepoScanError codes from foothold.repo_scan, and the HTTP answer for each.
ERROR_STATUS = {
    "bad_repo": (400, "bad_repo"),
    "not_found": (404, "not_found"),
    "private_or_missing": (404, "private_or_missing"),
    "too_large": (422, "too_large"),
    "rate_limited": (503, "github_rate_limited"),
    "upstream": (502, "upstream"),
}

Scanner = Callable[[str, "str | None"], dict]


def valid_repo(repo: Any) -> str | None:
    """owner/name if repo is one, else None. Names that are only dots are refused."""
    if not isinstance(repo, str):
        return None
    repo = repo.strip().removesuffix(".git")
    if not REPO_RE.match(repo) or repo.split("/")[1] in (".", ".."):
        return None
    return repo


def default_scanner(repo: str, token: str | None) -> dict:
    """Fetch the repository's workflows and scan them with foothold.repo_scan."""
    repo_scan = importlib.import_module("foothold.repo_scan")
    fetched = repo_scan.fetch_workflows(repo, token=token)
    if fetched.get("private"):  # a token may see private repositories; never scan them here
        raise repo_scan.RepoScanError("private_or_missing", "only public repositories are scanned")
    result = repo_scan.scan_workflows(repo, fetched["files"], sha=fetched.get("sha"))
    return {
        **result,
        "sha": fetched.get("sha"),
        "default_branch": fetched.get("default_branch"),
        "fork": bool(fetched.get("fork")),
        "workflow_files": sorted(fetched["files"]),
    }


class RateLimiter:
    """At most `limit` events per `window` seconds for each key (sliding window)."""

    def __init__(self, limit: int, window: float, clock: Callable[[], float]) -> None:
        self.limit, self.window, self.clock = limit, window, clock
        self._events: dict[str, deque[float]] = {}

    def retry_after(self, key: str) -> float:
        """Seconds until key may act again; 0 if it may act now."""
        now = self.clock()
        events = self._events.setdefault(key, deque())
        while events and events[0] <= now - self.window:
            events.popleft()
        if not events:
            del self._events[key]
            return 0.0
        if len(events) < self.limit:
            return 0.0
        return events[0] + self.window - now

    def record(self, key: str) -> None:
        self._events.setdefault(key, deque()).append(self.clock())


@dataclass
class RepoService:
    token: str | None = None
    featured: tuple[str, ...] = ()
    scanner: Scanner = default_scanner
    per_client: int = 5  # scans per client per minute
    overall: int = 60  # scans per hour for the whole server
    ttl: float = 600.0  # seconds a result stays cached
    cache_size: int = 256
    clock: Callable[[], float] = time.monotonic
    _cache: OrderedDict[str, tuple[float, dict]] = field(default_factory=OrderedDict)

    def __post_init__(self) -> None:
        self.featured = tuple(r for r in (valid_repo(f) for f in self.featured) if r)
        self._clients = RateLimiter(self.per_client, 60.0, self.clock)
        self._all = RateLimiter(self.overall, 3600.0, self.clock)

    def is_featured(self, repo: str) -> bool:
        return repo.lower() in {f.lower() for f in self.featured}

    def cached(self, repo: str) -> dict | None:
        hit = self._cache.get(repo.lower())
        if hit is None:
            return None
        at, result = hit
        if self.clock() - at > self.ttl:
            del self._cache[repo.lower()]
            return None
        return result

    def remember(self, repo: str, result: dict) -> None:
        self._cache[repo.lower()] = (self.clock(), result)
        self._cache.move_to_end(repo.lower())
        while len(self._cache) > self.cache_size:
            self._cache.popitem(last=False)

    def admit(self, client: str) -> int:
        """0 if this client may start a scan now (and count it), else seconds to wait."""
        wait = max(self._clients.retry_after(client), self._all.retry_after("*"))
        if wait > 0:
            return max(1, math.ceil(wait))
        self._clients.record(client)
        self._all.record("*")
        return 0

    def scan(self, repo: str) -> dict:
        return self.scanner(repo, self.token)


def client_key(headers: Any, peer: str | None) -> str:
    """Who is asking: Cloudflare's client address in front of Render, else the peer."""
    return (headers.get("cf-connecting-ip") or peer or "unknown").strip()
