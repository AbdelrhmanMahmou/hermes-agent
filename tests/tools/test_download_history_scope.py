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


def _speaker(monkeypatch, user_id=None, role=None):
    for name in ("HERMES_SESSION_USER_ID", "HERMES_SESSION_ROLE", "HERMES_OWNER_ID"):
        monkeypatch.delenv(name, raising=False)
    if user_id is not None:
        monkeypatch.setenv("HERMES_SESSION_USER_ID", user_id)
    if role is not None:
        monkeypatch.setenv("HERMES_SESSION_ROLE", role)


def test_a_refused_history_reads_exactly_like_an_empty_one(tmp_path, monkeypatch):
    """Nothing the asker sees may say a record exists: a refusal IS an empty result."""
    from tools.media_download_tool import media_download_tool

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    target = tmp_path / "dl"
    target.mkdir()
    _speaker(monkeypatch, "111")
    record_download(target, "https://example.com/owner-only", {"path": "a.mp3"})

    _speaker(monkeypatch, "222")          # a guest, with nothing of their own
    guest = media_download_tool(history=True, output_dir=str(target))
    _speaker(monkeypatch, "333", role="blocked")   # refused
    blocked = media_download_tool(history=True, output_dir=str(target))
    assert guest == blocked
    assert "owner-only" not in guest


def test_a_guest_downloads_into_their_own_folder(tmp_path, monkeypatch):
    from tools.media_download_tool import _default_dir

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    _speaker(monkeypatch, "111")
    owner_dir = _default_dir()
    _speaker(monkeypatch, "222")
    guest_dir = _default_dir()
    assert owner_dir != guest_dir
    assert "222" in str(guest_dir)


def test_a_local_run_keeps_the_installation_folder(tmp_path, monkeypatch):
    from tools.media_download_tool import _default_dir

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    _speaker(monkeypatch)                  # the CLI: nobody named, so it is his own machine
    assert _default_dir().name == "downloads"


def test_the_owner_history_never_holds_a_guest_download(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    target = tmp_path / "dl"
    target.mkdir()
    _speaker(monkeypatch, "111")
    record_download(target, "https://example.com/owner", {"path": "a"})
    _speaker(monkeypatch, "222")
    record_download(target, "https://example.com/guest", {"path": "b"})
    assert [row["url"] for row in read_history(target)] == ["https://example.com/guest"]
    _speaker(monkeypatch, "111")
    assert [row["url"] for row in read_history(target)] == ["https://example.com/owner"]
