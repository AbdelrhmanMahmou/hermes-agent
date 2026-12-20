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


def test_a_guest_wall_clock_with_no_zone_is_refused_not_read_in_the_installations_zone(speaker):
    answer = _call(action="set", text="اتصل بأمك", when="21:30")

    assert "error" in answer and "Africa/Cairo" in answer["error"]


def test_a_guests_stated_zone_is_remembered_and_used_from_then_on(speaker):
    assert _call(action="set", text="اتصل بأمك", when="21:30", timezone="Africa/Cairo")["success"] is True
    second = _call(action="set", text="اتصل بأمك تاني", when="22:00")

    assert second["success"] is True and second["timezone"] == "Africa/Cairo"


def test_a_duration_needs_no_zone_at_all(speaker):
    answer = _call(action="set", text="اسقي الزرع", when="in 10m")

    assert answer["success"] is True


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


def test_a_repeat_without_a_zone_is_refused_for_a_guest(speaker):
    answer = _call(action="set", text="اشرب مية", repeat={"kind": "daily", "time": "07:00"})

    assert "error" in answer and "Africa/Cairo" in answer["error"]


def test_a_repeat_becomes_a_rule_he_can_read_back(speaker):
    answer = _call(action="set", text="اشرب مية", timezone="Africa/Cairo",
                   repeat={"kind": "daily", "time": "07:00"})

    assert answer["success"] is True
    assert answer["repeat"]["kind"] == "daily"
    assert "07:00" in answer["repeat"]["reads"]
    listed = _call(action="list")
    assert listed["pending"][0]["repeat"]["kind"] == "daily"


def test_an_incomplete_repeat_is_refused_and_names_the_missing_field(speaker):
    answer = _call(action="set", text="اشرب مية", timezone="Africa/Cairo", repeat={"kind": "weekly"})

    assert "error" in answer
    assert "time" in answer["error"] and "days" in answer["error"]


def test_snooze_pushes_the_reminder_back_by_the_interval_he_says(speaker):
    created = _call(action="set", text="اسقي الزرع", when="in 10m")

    snoozed = _call(action="snooze", reminder_id=created["reminder_id"], when="in 25m")

    assert snoozed["success"] is True
    assert snoozed["local_due"] == "2026-12-20T11:25:00+02:00"


def test_snooze_without_an_id_takes_the_one_that_just_fired(speaker, tmp_path):
    created = _call(action="set", text="اسقي الزرع", when="in 10m")
    sent = []
    engine_mod.ReminderEngine(root=tmp_path, now_fn=lambda: datetime(2026, 12, 20, 9, 11, tzinfo=UTC),
                              deliver_fn=lambda route, text: (sent.append(text), (True, None))[1]).tick()
    assert sent

    snoozed = _call(action="snooze", when="in 10m")

    assert snoozed["success"] is True and snoozed["reminder_id"] == created["reminder_id"]


def test_dismiss_is_done_with_it(speaker):
    created = _call(action="set", text="اسقي الزرع", when="in 10m")

    assert _call(action="dismiss", reminder_id=created["reminder_id"])["success"] is True
    assert _call(action="list")["pending"] == []


def test_snooze_only_pushes_back_never_forward(speaker):
    created = _call(action="set", text="اسقي الزرع", when="in 3h")

    refused = _call(action="snooze", reminder_id=created["reminder_id"], when="in 10m")

    assert "error" in refused
