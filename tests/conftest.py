import pytest


@pytest.fixture(autouse=True)
def _history_in_tmp(tmp_path, monkeypatch):
    """The web app remembers scans for its trend chart: keep that file out of the repository during tests."""
    monkeypatch.setenv("WORKFLOWTRIM_HISTORY", str(tmp_path / "app_history.db"))
