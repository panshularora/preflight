import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from preflight import produck, sources, store


@pytest.fixture(autouse=True)
def no_waiting_and_no_real_memory(tmp_path, monkeypatch):
    """Nothing here may wait, use the real key, or touch the real memory."""
    monkeypatch.setattr(produck, "WAITS", (0, 0, 0))
    monkeypatch.setattr(sources, "WAITS", (0, 0, 0))
    monkeypatch.setattr(store, "FILE", tmp_path / "test.db")
    monkeypatch.setenv("PRODUCK_API_KEY", "a-key-for-tests")
