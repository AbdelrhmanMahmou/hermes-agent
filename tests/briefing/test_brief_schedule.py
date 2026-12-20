"""His own moment: the hour he named, or his own window with a different moment every day."""

from datetime import UTC, date, datetime, timedelta
from itertools import pairwise

import pytest

from briefing import schedule as schedule_mod

CAIRO = "Africa/Cairo"


def _window(salt="abcd1234"):
    return {
        "enabled": True,
        "mode": "window",
        "window_start": "07:00",
        "window_end": "10:30",
        "timezone": CAIRO,
        "salt": salt,
        "language": "ar",
        "route": {"platform": "telegram", "chat_id": "42"},
        "sources": ["free_games"],
    }


def _fixed(at="07:00"):
    return {
        "enabled": True,
        "mode": "fixed",
        "time": at,
        "timezone": CAIRO,
        "language": "ar",
        "route": {"platform": "telegram", "chat_id": "42"},
        "sources": ["free_games"],
    }


def test_no_hour_and_no_window_means_no_brief_yet():
    assert schedule_mod.target({}, "id", date(2026, 12, 20)) is None
    assert schedule_mod.target({"mode": "fixed"}, "id", date(2026, 12, 20)) is None
    assert schedule_mod.due({}, "id", datetime(2026, 12, 20, 9, tzinfo=UTC)) is False


def test_a_fixed_hour_is_kept_exactly():
    assert schedule_mod.target(_fixed("06:45"), "id", date(2026, 12, 20)) == "06:45"


def test_nothing_is_sent_before_his_hour_and_never_twice_in_one_day():
    current = _fixed("07:00")
    early = datetime(2026, 12, 20, 4, 0, tzinfo=UTC)  # 06:00 in Cairo
    late = datetime(2026, 12, 20, 6, 0, tzinfo=UTC)  # 08:00 in Cairo
    assert schedule_mod.due(current, "id", early) is False
    assert schedule_mod.due(current, "id", late) is True
    current["last_sent_day"] = "2026-12-20"
    assert schedule_mod.due(current, "id", late) is False


def test_the_moment_lands_inside_his_window():
    for offset in range(30):
        day = date(2026, 12, 1) + timedelta(days=offset)
        at = schedule_mod.target(_window(), "id", day)
        assert "07:00" <= at < "10:30"


def test_the_moment_moves_from_day_to_day_and_is_not_a_two_value_rotation():
    days = [date(2026, 12, 1) + timedelta(days=offset) for offset in range(14)]
    moments = [schedule_mod.target(_window(), "id", day) for day in days]
    assert len(set(moments)) >= 10
    assert all(later != earlier for earlier, later in pairwise(moments))


def test_the_same_day_always_gives_the_same_moment():
    first = schedule_mod.target(_window(), "id", date(2026, 12, 20))
    assert first == schedule_mod.target(_window(), "id", date(2026, 12, 20))


def test_two_people_do_not_draw_the_same_moment():
    day = date(2026, 12, 20)
    assert schedule_mod.target(_window(), "telegram-1", day) != schedule_mod.target(_window(), "telegram-2", day)


def test_a_window_that_does_not_open_is_a_fixed_moment_not_a_crash():
    broken = _window() | {"window_start": "10:00", "window_end": "07:00"}
    assert schedule_mod.target(broken, "id", date(2026, 12, 20)) == "10:00"


@pytest.mark.parametrize("language", ["ar", "en"])
def test_what_is_set_is_said_in_his_own_words(language):
    note = schedule_mod.describe(_window(), language)
    assert "07:00" in note and "10:30" in note
    assert schedule_mod.describe({"enabled": False}, language) != note


def test_make_stores_no_hour_for_a_window_and_a_salt_for_the_draw():
    made = schedule_mod.make(mode="window", timezone=CAIRO, language="ar", route={"chat_id": "42"})
    assert "time" not in made
    assert made["window_start"] == schedule_mod.MORNING[0]
    assert len(made["salt"]) == 8
    fixed = schedule_mod.make(mode="fixed", time="08:00", timezone=CAIRO, language="ar", route={"chat_id": "42"})
    assert fixed["time"] == "08:00"
