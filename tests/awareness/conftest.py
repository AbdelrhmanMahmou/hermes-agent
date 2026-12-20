"""Each test gets its own pending-question store instead of the profile's live file."""

import pytest


@pytest.fixture(autouse=True)
def _own_pending_store(tmp_path, monkeypatch):
    monkeypatch.setenv("AWARENESS_PENDING_DIR", str(tmp_path / "pending"))
    yield
