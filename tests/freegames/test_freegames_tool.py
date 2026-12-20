"""The tool a person calls: today's list, and a morning hour only when he gives one."""

import json
from datetime import UTC, datetime

import pytest

from freegames.aggregate import Report
from freegames.daily import DailyStore
from freegames.model import AGGREGATOR_ONLY, KEEP, SAID_KEEP, Offer, SourceResult
from gateway.user_scope import NOTHING_THERE, Identity, UserScope
from tools import free_games_tool

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
ROUTE = {"platform": "telegram", "chat_id": "42", "thread_id": None}


def _report() -> Report:
    offers = (
        Offer("Epic Games", "1000xRESIST", KEEP, SAID_KEEP, "https://store.epicgames.com/en-US/p/1000xresist-fd0537", "epic", ends_at="2026-12-20T16:00:00.000Z", worth="$19.99"),
        Offer("Epic Games", "Bunnyhop", "unclear", AGGREGATOR_ONLY, "https://store.epicgames.com/p/bunnyhop-a179fb", "gamerpower"),
    )
    sources = (SourceResult("epic", True, 1), SourceResult("steam", False, 0, "HTTP 503"), SourceResult("gamerpower", True, 2))
    return Report(offers=offers, sources=sources, discounts=(), generated_at=NOW)


@pytest.fixture
def speaker(tmp_path, monkeypatch):
    scope = UserScope(Identity("telegram", "42", "owner"), base=tmp_path)
    monkeypatch.setattr(free_games_tool, "_scope", lambda: scope)
    monkeypatch.setattr(free_games_tool, "_route", lambda: dict(ROUTE))
    monkeypatch.setattr(free_games_tool, "_default_zone", lambda: "Africa/Cairo")
    monkeypatch.setattr(free_games_tool, "collect", lambda **kwargs: _report())
    return scope


def _call(**args):
    return json.loads(free_games_tool.free_games_tool(**args))


def test_the_list_answers_with_links_and_end_dates(speaker):
    payload = _call(action="list")
    assert payload["success"] is True
    assert payload["keep"][0]["claim_url"].startswith("https://store.epicgames.com/")
    assert payload["keep"][0]["ends_known"] is True
    assert "1000xRESIST" in payload["text"]
    assert payload["missing_sources"] == ["steam"]


def test_an_unconfirmed_entry_is_not_counted_as_keep(speaker):
    payload = _call(action="list")
    assert [row["title"] for row in payload["keep"]] == ["1000xRESIST"]
    assert [row["title"] for row in payload["unclear"]] == ["Bunnyhop"]


def test_remind_without_a_time_asks_instead_of_choosing(speaker):
    payload = _call(action="remind")
    assert payload["scheduled"] is False
    assert payload["needs_time"] is True
    assert "كام" in payload["question"]
    assert DailyStore.for_scope(speaker).load()["daily"] is None


def test_remind_with_words_instead_of_a_time_asks_too(speaker):
    payload = _call(action="remind", time="كل يوم الصبح")
    assert payload["needs_time"] is True
    assert DailyStore.for_scope(speaker).load()["daily"] is None


def test_remind_with_the_time_he_gave_sets_it(speaker):
    payload = _call(action="remind", time="7 am")
    assert payload["scheduled"] is True
    assert payload["time"] == "07:00"
    assert payload["timezone"] == "Africa/Cairo"
    stored = DailyStore.for_scope(speaker).load()["daily"]
    assert stored["enabled"] is True
    assert stored["time"] == "07:00"
    assert stored["route"]["chat_id"] == "42"


def test_status_and_stop_work_on_his_own_setting(speaker):
    _call(action="remind", time="07:00")
    assert _call(action="status")["time"] == "07:00"
    assert _call(action="stop")["enabled"] is False
    assert _call(action="status")["enabled"] is False


def test_a_blocked_speaker_hears_the_same_words_as_a_miss(tmp_path, monkeypatch):
    blocked = UserScope(Identity("telegram", "99", "blocked"), base=tmp_path)
    monkeypatch.setattr(free_games_tool, "_scope", lambda: blocked)
    payload = json.loads(free_games_tool.free_games_tool(action="remind", time="07:00"))
    assert payload["success"] is False
    assert NOTHING_THERE in payload["error"]


def test_the_tool_is_registered_as_its_own_toolset():
    from tools.registry import registry

    entry = registry.get_entry("free_games")
    assert entry is not None
    assert entry.toolset == "free_games"
    assert entry.schema["name"] == "free_games"
    assert "ask him what time" in entry.schema["description"]
