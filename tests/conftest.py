from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def acme() -> Path:
    return ROOT / "fixtures" / "acme"
