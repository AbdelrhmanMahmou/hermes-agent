"""The tool a person actually calls: one speaker's reminders, and nobody else's."""

import json
from datetime import UTC, datetime

import pytest

from gateway.user_scope import Identity, UserScope
from reminders import engine as engine_mod
from reminders import store as store_mod
from tools import reminder_tools

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
ROUTE = {"platform": "whatsapp", "chat_id": "201227269960", "thread_id": None}


@pytest.fixture
def speaker(tmp_path, monkeypatch):
    """Point the tool at one guest's own space and a fixed chat and clock."""
    scope = UserScope(Identity("whatsapp", "201227269960", "guest"), base=tmp_path)
    monkeypatch.setattr(reminder_tools, "_scope", lambda: scope)
    monkeypatch.setattr(reminder_tools, "_route", lambda: dict(ROUTE))
    monkeypatch.setattr(reminder_tools, "_now", lambda: NOW)
    monkeypatch.setattr(reminder_tools, "_default_zone", lambda: "Africa/Cairo")
    return scope


def _call(**args):
    return json.loads(reminder_tools.reminder_tool(**args))


def test_a_guest_sets_a_timer_and_it_is_theirs(speaker):
    answer = _call(action="set", text="اتصل بأمك", when="in 1h")

    assert answer["success"] is True
    assert answer["local_due"] == "2026-12-20T12:00:00+02:00"
    assert answer["timezone"] == "Africa/Cairo"
    listed = _call(action="list")
    assert [item["text"] for item in listed["pending"]] == ["اتصل بأمك"]


def test_a_guests_naive_time_says_which_zone_it_used(speaker):
    answer = _call(action="set", text="اتصل بأمك", when="21:30")

    assert "Africa/Cairo" in answer["note"]


def test_the_chat_a_reminder_goes_to_is_never_taken_from_the_arguments(speaker):
    _call(action="set", text="اتصل بأمك", when="in 1h", platform="telegram", chat_id="999", route=ROUTE)

    store = store_mod.ReminderStore.for_scope(speaker)
    assert store.load()["reminders"][0]["route"] == ROUTE


def test_a_second_speaker_cannot_list_or_cancel_the_first_ones_reminder(speaker, tmp_path, monkeypatch):
    first = _call(action="set", text="اتصل بأمك", when="in 1h")
    other = UserScope(Identity("telegram", "777", "guest"), base=tmp_path)
    monkeypatch.setattr(reminder_tools, "_scope", lambda: other)
    monkeypatch.setattr(reminder_tools, "_route", lambda: {"platform": "telegram", "chat_id": "777", "thread_id": None})

    assert _call(action="list")["pending"] == []
    refused = _call(action="cancel", reminder_id=first["reminder_id"])
    assert refused.get("error")

    monkeypatch.setattr(reminder_tools, "_scope", lambda: speaker)
    assert [item["id"] for item in _call(action="list")["pending"]] == [first["reminder_id"]]


def test_a_reminder_with_no_chat_to_go_to_is_refused(speaker, monkeypatch):
    monkeypatch.setattr(reminder_tools, "_route", lambda: {"platform": "cli", "chat_id": "", "thread_id": None})

    answer = _call(action="set", text="اتصل بأمك", when="in 1h")

    assert "error" in answer


def test_a_time_in_the_past_is_refused(speaker):
    assert "error" in _call(action="set", text="فات", when="2026-12-20T08:00:00+02:00")


def test_prayer_reminders_arm_around_the_next_adhan_and_record_that_he_prayed(speaker):
    answer = _call(action="prayer_set", city="cairo")

    assert answer["success"] is True
    assert answer["prayer"]["timezone"] == "Africa/Cairo"
    assert answer["next"]["prayer"] == "dhuhr"
    assert sorted(item["phase"] for item in answer["armed"]) == ["followup", "nudge"]

    recorded = _call(action="prayed", prayer="dhuhr")

    assert recorded["success"] is True
    assert recorded["recorded"]["prayer"] == "dhuhr"
    assert _call(action="status")["prayed_today"] == ["dhuhr"]


def test_turning_prayer_reminders_off_cancels_what_was_armed(speaker):
    _call(action="prayer_set", city="cairo")

    _call(action="prayer_off")

    assert [item for item in _call(action="list")["pending"] if item["kind"] == "prayer"] == []


def test_the_whole_way_through_the_tool_to_a_fired_reminder(speaker, tmp_path):
    """Set through the tool, fire through the engine: what the speaker gets back is their own words."""
    assert _call(action="set", text="اسقي الزرع", when="in 30m")["success"] is True
    sent = []
    later = datetime(2026, 12, 20, 9, 31, tzinfo=UTC)

    def deliver(route, text):
        sent.append((route, text))
        return True, None

    engine = engine_mod.ReminderEngine(root=tmp_path, now_fn=lambda: later, deliver_fn=deliver)

    engine.tick()

    assert sent == [(ROUTE, "⏰ اسقي الزرع")]


def test_an_unknown_action_says_what_the_actions_are(speaker):
    assert "error" in _call(action="snooze")


def test_the_guest_utility_tier_hands_a_guest_the_reminder_tool():
    from gateway.guest_tier import UTILITY_TOOLSETS, toolsets_for_role

    assert "reminder" in UTILITY_TOOLSETS
    assert "reminder" in toolsets_for_role("guest")
    assert toolsets_for_role("owner") is None  # None = unrestricted, () = no tools
