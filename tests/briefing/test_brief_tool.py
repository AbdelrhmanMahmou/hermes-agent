"""The tool: today's brief on demand, his hour or his window, and never an hour he did not give."""

import json

import pytest

from briefing.model import Item, SourceFeed
from freegames.model import KEEP, SAID_KEEP, Offer
from gateway.user_scope import NOTHING_THERE, Identity, UserScope
from tools import brief_tool

ROUTE = {"platform": "telegram", "chat_id": "42", "thread_id": None}


def _offer_item():
    offer = Offer("Epic Games", "1000xRESIST", KEEP, SAID_KEEP,
                  "https://store.epicgames.com/en-US/p/1000xresist-fd0537", "epic", ends_date="2026-12-20")
    return Item(source="free_games", key="epic:1000xresist", title=offer.title, url=offer.claim_url,
                group="keep", weight=0.9, tags=(offer.store,), payload=offer)


@pytest.fixture
def speaker(tmp_path, monkeypatch):
    scope = UserScope(Identity("telegram", "42", "owner"), base=tmp_path)
    monkeypatch.setattr(brief_tool, "_scope", lambda: scope)
    monkeypatch.setattr(brief_tool, "_route", lambda: dict(ROUTE))
    monkeypatch.setattr(brief_tool, "_session_id", lambda: "session-1")
    monkeypatch.setattr(brief_tool, "_default_zone", lambda: "Africa/Cairo")
    monkeypatch.setattr(brief_tool, "feeds_for", lambda names: {"free_games": SourceFeed(items=(_offer_item(),))})
    return scope


def _call(**args):
    return json.loads(brief_tool.brief_tool(**args))


def test_today_brief_is_built_and_not_sent(speaker):
    payload = _call(action="now")
    assert payload["success"] is True
    assert payload["sent"] is False
    assert "1000xRESIST" in payload["text"]
    assert payload["items"][0]["url"].startswith("https://store.epicgames.com/")


def test_a_brief_with_nothing_worth_sending_says_so(speaker, monkeypatch):
    monkeypatch.setattr(brief_tool, "feeds_for", lambda names: {"free_games": SourceFeed(items=())})
    payload = _call(action="now")
    assert payload["quiet"] is True
    assert "مفيش حاجة تستاهل" in payload["text"]


def test_schedule_without_a_time_asks_instead_of_choosing(speaker):
    payload = _call(action="schedule")
    assert payload["scheduled"] is False
    assert payload["needs_time"] is True
    assert "وقت ثابت" in payload["question"]
    assert _call(action="status")["enabled"] is False


def test_schedule_with_the_hour_he_gave_sets_it(speaker):
    payload = _call(action="schedule", time="7 am")
    assert payload["scheduled"] is True
    assert payload["mode"] == "fixed"
    assert payload["time"] == "07:00"
    status = _call(action="status")
    assert status["enabled"] is True
    assert status["origin"] == "brief"
    assert status["timezone"] == "Africa/Cairo"


def test_schedule_with_a_window_keeps_the_morning_and_moves_inside_it(speaker):
    payload = _call(action="schedule", mode="window")
    assert payload["window"] == ["09:00", "12:00"]
    assert "بتختلف كل يوم" in payload["note"]
    status = _call(action="status")
    assert status["mode"] == "window"
    assert status["today"] != status["tomorrow"]


def test_stop_and_status_work_on_his_own_setting(speaker):
    _call(action="schedule", time="07:00")
    assert _call(action="stop")["enabled"] is False
    assert _call(action="status")["enabled"] is False


def test_the_sources_list_says_which_are_on(speaker):
    payload = _call(action="sources")
    names = {row["name"]: row for row in payload["sources"]}
    assert names["free_games"]["on"] is True
    assert names["hn"]["on"] is False
    assert payload["scheduled"] is False


def test_saying_more_or_less_is_remembered(speaker):
    assert _call(action="feedback", term="Vampire Party", polarity="more")["polarity"] == "more"
    status = _call(action="status")
    assert status["learned"] == "+1 / -0"


def test_the_status_is_honest_about_what_signal_exists(speaker):
    assert "إشعار قراءة" in _call(action="status")["signals"]


def test_a_blocked_speaker_hears_the_same_words_as_a_miss(tmp_path, monkeypatch):
    blocked = UserScope(Identity("telegram", "99", "blocked"), base=tmp_path)
    monkeypatch.setattr(brief_tool, "_scope", lambda: blocked)
    payload = json.loads(brief_tool.brief_tool(action="schedule", time="07:00"))
    assert payload["success"] is False
    assert NOTHING_THERE in payload["error"]


def test_the_tool_is_registered_as_its_own_toolset():
    from tools.registry import registry

    entry = registry.get_entry("brief")
    assert entry is not None
    assert entry.toolset == "brief"
    assert entry.schema["name"] == "brief"
    assert "never pick an hour for him" in entry.schema["description"]


def test_the_tool_rides_deferred_so_it_costs_nothing_per_call():
    """Set up once, then runs on its own: it must not ride in every call's tools[]."""
    from tools.deferral import ToolSearchConfig, is_deferrable_tool_name

    default = ToolSearchConfig.from_raw(None).effective_defer_tools
    assert is_deferrable_tool_name("brief", default) is True


def test_the_tool_is_discovered_without_anyone_importing_it_by_hand():
    """The registry imports its module list at startup; a tool missing from it never exists."""
    from tools.registry import _TOOL_MODULES

    assert "tools.brief_tool" in _TOOL_MODULES
