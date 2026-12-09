"""Stop a relate serve before the instance runs out of memory.

Render stops every process of the instance when its memory limit is reached, so the
kernel never gets to stop only the relate serve that ran out. Relate's own limits do not
bound every statement's memory: an undirected variable-length match grows a relate serve
by hundreds of megabytes a second. This watchdog reads each relate serve's resident
memory every 20 ms and stops the largest one with SIGKILL when one passes
FOOTHOLD_RELATE_MAX_MB or all of them together pass FOOTHOLD_RELATE_TOTAL_MB. start.sh
starts a stopped relate serve again; Caddy and foothold api are never touched.

Standard library only: it runs on the image's system python3.
"""

from __future__ import annotations

import os
import signal
import sys
import time
from pathlib import Path

PROC = Path("/proc")
INTERVAL = 0.02
RESCAN = 0.5


def relate_serves(proc: Path = PROC) -> list[int]:
    """The process ids whose command line starts with `relate serve`."""
    pids = []
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            argv = (entry / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if len(argv) > 1 and os.path.basename(argv[0]) == b"relate" and argv[1] == b"serve":
            pids.append(int(entry.name))
    return sorted(pids)


def rss_mb(pid: int, proc: Path = PROC) -> int | None:
    """Resident memory of one process in MiB, or None once it has ended."""
    try:
        for line in (proc / str(pid) / "status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        return None
    return 0


def over(sizes: dict[int, int], one: int, total: int) -> int | None:
    """The process to stop, if any: the largest, when one or all are over the limits."""
    if not sizes:
        return None
    largest = max(sizes, key=lambda pid: sizes[pid])
    if sizes[largest] > one or sum(sizes.values()) > total:
        return largest
    return None


def watch(one: int, total: int, proc: Path = PROC) -> None:
    pids: list[int] = []
    scanned = 0.0
    while True:
        now = time.monotonic()
        if now - scanned >= RESCAN:
            pids, scanned = relate_serves(proc), now
        sizes = {pid: mb for pid in pids if (mb := rss_mb(pid, proc)) is not None}
        victim = over(sizes, one, total)
        if victim is not None:
            print(
                f"foothold-watchdog: relate serve {victim} holds {sizes[victim]} MiB "
                f"({sum(sizes.values())} MiB in all); stopping it",
                file=sys.stderr,
                flush=True,
            )
            try:
                os.kill(victim, signal.SIGKILL)
            except ProcessLookupError:
                pass
            scanned = 0.0
        time.sleep(INTERVAL)


def main() -> None:
    one = int(os.environ.get("FOOTHOLD_RELATE_MAX_MB", "160"))
    total = int(os.environ.get("FOOTHOLD_RELATE_TOTAL_MB", "224"))
    watch(one, total)


if __name__ == "__main__":
    main()
