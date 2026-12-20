"""Download history is per speaker, not one shared file."""

from pathlib import Path

from tools.media_download_tool import _history_path, read_history, record_download


def test_history_goes_to_the_speakers_own_space(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("HERMES_SESSION_PLATFORM", "telegram")
    monkeypatch.setenv("HERMES_SESSION_USER_ID", "111")
    target = tmp_path / "dl"
    target.mkdir()
    record_download(target, "https://example.com/a", {"path": "a.mp3", "title": "a"})
    own = _history_path(target)
    assert own.parent != target
    assert "111" in str(own)
    assert read_history(target)[0]["url"] == "https://example.com/a"


def test_two_people_do_not_share_history(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    target = tmp_path / "dl"
    target.mkdir()
    monkeypatch.setenv("HERMES_SESSION_USER_ID", "111")
    record_download(target, "https://example.com/a", {"path": "a"})
    monkeypatch.setenv("HERMES_SESSION_USER_ID", "222")
    assert read_history(target) == []
