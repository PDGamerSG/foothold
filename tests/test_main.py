import subprocess
import sys

from foothold import __version__


def test_runs_as_a_module():
    out = subprocess.run(
        [sys.executable, "-m", "foothold", "--version"], capture_output=True, text=True
    )
    assert out.returncode == 0
    assert out.stdout.strip() == f"foothold {__version__}"
