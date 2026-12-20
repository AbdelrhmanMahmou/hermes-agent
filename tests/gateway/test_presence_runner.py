"""The check-in really fires: one voice note, then silence until he answers."""

import asyncio
from datetime import datetime, timedelta

from gateway import presence_runner
from gateway.presence_checkin import observe
from gateway.presence_checkin import PresenceIndex, PresenceStore
from gateway.presence_runner import note_message, run_once


class _Result:
    def __init__(self, success=True):
        self.success = success


class _Adapter:
    def __init__(self):
        self.sent = []

    async def play_tts(self, *, chat_id, audio_path, caption=None):
        self.sent.append({"chat_id": chat_id, "path": audio_path, "caption": caption})
        return _Result()


def _fake_speech(monkeypatch, _adapter=None):
    """Stand in for the engine: the real synthesis is exercised by the live run, not here."""
    async def speak(adapter_arg, chat_id, line):
        adapter_arg.sent.append({"chat_id": chat_id, "path": "/tmp/fake.ogg", "caption": None,
                                 "line": line})
        return True, "/tmp/fake.ogg", None
    monkeypatch.setattr(presence_runner, "speak_checkin", speak)


def _enable(base, key="telegram-111", now=None):
    """A week of him talking at 9-11, then silence: the rhythm is what triggers the check-in."""
    store = PresenceStore(base / key)
    store.set_enabled(True)
    state = store.load()
    state.platform, state.chat_id = "telegram", "chat-1"
    for day in range(7):
        for hour in (9, 10, 11):
            observe(state, datetime(2026, 12, 13 + day, hour, 5))
    store.save(state)
    PresenceIndex(base).add(key, "telegram", "chat-1")
    return store


def test_a_checkin_fires_once_as_a_voice_note(tmp_path, monkeypatch):
    _fake_speech(monkeypatch)
    _enable(tmp_path)
    adapter = _Adapter()
    sent = asyncio.run(run_once(tmp_path, lambda platform: adapter,
                                now=datetime(2026, 12, 21, 10, 40)))
    assert sent and len(adapter.sent) == 1
    assert adapter.sent[0]["caption"] is None  # a voice note alone, no text copy


def test_no_second_checkin_without_an_answer(tmp_path, monkeypatch):
    _fake_speech(monkeypatch)
    _enable(tmp_path)
    adapter = _Adapter()
    asyncio.run(run_once(tmp_path, lambda platform: adapter, now=datetime(2026, 12, 21, 10, 40)))
    asyncio.run(run_once(tmp_path, lambda platform: adapter, now=datetime(2026, 12, 21, 12, 30)))
    assert len(adapter.sent) == 1


def test_his_reply_reopens_it(tmp_path, monkeypatch):
    _fake_speech(monkeypatch)
    store = _enable(tmp_path)
    adapter = _Adapter()
    asyncio.run(run_once(tmp_path, lambda platform: adapter, now=datetime(2026, 12, 21, 10, 40)))
    note_message(tmp_path, "telegram-111", "telegram", "chat-1", now=datetime(2026, 12, 21, 10, 0))
    async def says_yes(situation):
        return True

    asyncio.run(run_once(tmp_path, lambda platform: adapter, now=datetime(2026, 12, 21, 11, 40),
                         ask_model=says_yes))
    assert len(adapter.sent) == 2
    assert store.load().unanswered is True


def test_a_disabled_identity_sends_nothing(tmp_path, monkeypatch):
    _fake_speech(monkeypatch)
    _enable(tmp_path)
    store = PresenceStore(tmp_path / "telegram-111")
    store.set_enabled(False)
    adapter = _Adapter()
    assert asyncio.run(run_once(tmp_path, lambda platform: adapter,
                                now=datetime(2026, 12, 21, 10, 40))) == []
