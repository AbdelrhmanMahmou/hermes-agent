"""The download poll: options come from the menu, and the tap maps back to a menu number."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

pytest.importorskip("telegram")

from plugins.platforms.telegram.adapter import TelegramAdapter  # noqa: E402

MENU = [
    {"n": 1, "kind": "audio", "label": "صوت بس (mp3)", "size_text": "الحجم بيتحدد وقت التحميل"},
    {"n": 2, "kind": "video", "height": 720, "label": "720p mp4", "size_text": "317 ميجا"},
    {"n": 3, "kind": "video", "height": 360, "label": "360p mp4", "size_text": "59 ميجا"},
]


class FakeBot:
    def __init__(self):
        self.calls = []

    async def do_api_request(self, method, api_kwargs=None):
        self.calls.append((method, api_kwargs))
        return {"message_id": 42, "poll": {"id": "poll-1"}}


def _adapter():
    adapter = object.__new__(TelegramAdapter)
    adapter._bot = FakeBot()
    adapter._poll_state = {}
    return adapter


def test_the_poll_carries_the_menu_options_and_is_not_anonymous():
    adapter = _adapter()
    result = asyncio.run(adapter.send_download_poll("chat-1", MENU, "sess-1", lambda number, label: None))
    assert result.success is True
    method, payload = adapter._bot.calls[0]
    assert method == "sendPoll"
    assert payload["is_anonymous"] is False
    assert payload["allows_multiple_answers"] is False
    assert [option["text"].split(".")[0] for option in payload["options"]] == ["1", "2", "3"]
    assert "poll-1" in adapter._poll_state


def test_a_tap_comes_back_as_the_menu_number_the_tool_expects():
    adapter = _adapter()
    picked = {}
    asyncio.run(adapter.send_download_poll(
        "chat-1", MENU, "sess-1", lambda number, label: picked.update(number=number, label=label)))
    update = SimpleNamespace(poll_answer=SimpleNamespace(poll_id="poll-1", option_ids=[1]))
    asyncio.run(adapter._handle_poll_answer(update, None))
    assert picked["number"] == 2
    assert "720p" in picked["label"]


def test_a_poll_needs_at_least_two_options():
    adapter = _adapter()
    result = asyncio.run(adapter.send_download_poll("chat-1", MENU[:1], "sess-1", lambda *a: None))
    assert result.success is False
    assert adapter._bot.calls == []
