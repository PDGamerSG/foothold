"""deploy/query/watchdog.py stops the right relate serve before the instance runs out."""

import importlib.util
import os
import signal
import subprocess
import sys

import pytest
from conftest import ROOT

SOURCE = ROOT / "deploy" / "query" / "watchdog.py"
spec = importlib.util.spec_from_file_location("watchdog", SOURCE)
watchdog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watchdog)


def _proc(root, pid, argv, rss_kb=None):
    d = root / str(pid)
    d.mkdir()
    (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
    if rss_kb is not None:
        (d / "status").write_text(f"Name:\tx\nVmPeak:\t999999 kB\nVmRSS:\t{rss_kb} kB\n")


def test_finds_only_relate_serve_processes(tmp_path):
    _proc(tmp_path, 7, ["relate", "serve", "--database", "/srv/foothold/acme.rl"])
    _proc(tmp_path, 9, ["/usr/local/bin/relate", "serve", "--database", "/srv/x.rl"])
    _proc(tmp_path, 10, ["/opt/foothold/.venv/bin/python", "foothold", "api"])
    _proc(tmp_path, 11, ["caddy", "run"])
    _proc(tmp_path, 12, ["relate", "query"])
    _proc(tmp_path, 13, ["bash", "-c", "relate serve"])
    (tmp_path / "self").mkdir()
    assert watchdog.relate_serves(tmp_path) == [7, 9]


def test_reads_resident_memory_in_mib(tmp_path):
    _proc(tmp_path, 7, ["relate", "serve"], rss_kb=171_520)
    assert watchdog.rss_mb(7, tmp_path) == 167
    assert watchdog.rss_mb(8, tmp_path) is None


@pytest.mark.parametrize(
    ("sizes", "victim"),
    [
        ({}, None),
        ({7: 30, 9: 70}, None),
        ({7: 30, 9: 161}, 9),  # one over FOOTHOLD_RELATE_MAX_MB
        ({7: 120, 9: 110}, 7),  # together over FOOTHOLD_RELATE_TOTAL_MB
        ({7: 160, 9: 64}, None),  # at the limits, not over
    ],
)
def test_stops_the_largest_when_one_or_all_are_over(sizes, victim):
    assert watchdog.over(sizes, 160, 224) == victim


def test_defaults_leave_room_for_caddy_and_foothold_api_on_512_mb():
    text = SOURCE.read_text()
    one = int(text.split('"FOOTHOLD_RELATE_MAX_MB", "')[1].split('"')[0])
    total = int(text.split('"FOOTHOLD_RELATE_TOTAL_MB", "')[1].split('"')[0])
    # Measured: foothold api about 100 MiB under edit checks, Caddy 45 MiB, and a
    # relate serve 72 MiB under 30 concurrent cross-repository queries.
    assert 72 < one <= total
    assert total + 100 + 45 + 64 < 512  # 64 MiB for growth between two reads


@pytest.mark.skipif(not os.path.isdir("/proc/self"), reason="needs Linux /proc")
def test_stops_a_real_process_that_outgrows_the_limit(tmp_path):
    # A process whose command line reads `relate serve` and that holds 64 MiB.
    (tmp_path / "serve").write_text('import time\nb = b"x" * (64 << 20)\ntime.sleep(30)\n')
    child = subprocess.Popen(["relate", "serve"], executable=sys.executable, cwd=tmp_path)
    env = {**os.environ, "FOOTHOLD_RELATE_MAX_MB": "32", "FOOTHOLD_RELATE_TOTAL_MB": "64"}
    dog = subprocess.Popen([sys.executable, str(SOURCE)], env=env, stderr=subprocess.PIPE)
    try:
        assert child.wait(timeout=10) == -signal.SIGKILL
    finally:
        dog.kill()
        child.kill()
    assert b"stopping it" in dog.stderr.read()


def test_start_script_runs_the_watchdog_and_the_image_carries_it():
    start = (ROOT / "deploy" / "query" / "start.sh").read_text()
    dockerfile = (ROOT / "deploy" / "query" / "Dockerfile").read_text()
    assert "keep /usr/bin/python3 -I /usr/local/bin/foothold-watchdog &" in start
    assert "COPY deploy/query/watchdog.py /usr/local/bin/foothold-watchdog" in dockerfile
    # Standard library only: the image's system python3 runs it, outside the venv.
    imports = [
        line.split()[1]
        for line in SOURCE.read_text().splitlines()
        if line.startswith(("import ", "from "))
    ]
    assert set(imports) <= {"__future__", "os", "signal", "sys", "time", "pathlib"}
