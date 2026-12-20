"""When a reminder is due, in the speaker's own zone - including the two days a year DST rewrites."""

from datetime import UTC, date, datetime, timedelta

import pytest

from reminders.parse import Due, WhenError, parse_duration, parse_when, resolve_wall, zone_for

CAIRO = zone_for("Africa/Cairo")
LONDON = zone_for("Europe/London")


def _now(zone=CAIRO, **parts):
    return datetime(2026, 12, 20, 10, 0, tzinfo=zone).replace(**parts)


def test_a_duration_is_relative_to_now_in_the_speakers_zone():
    due = parse_when("in 1h30m", CAIRO, _now())

    assert due.at == datetime(2026, 12, 20, 11, 30, tzinfo=CAIRO)
    assert due.utc == datetime(2026, 12, 20, 9, 30, tzinfo=UTC)


@pytest.mark.parametrize("phrase, expected", [
    ("in 45m", timedelta(minutes=45)),
    ("in 30 minutes", timedelta(minutes=30)),
    ("in 2 hours", timedelta(hours=2)),
    ("in 1 hour 30 minutes", timedelta(hours=1, minutes=30)),
    ("in 90s", timedelta(seconds=90)),
])
def test_spoken_durations(phrase, expected):
    assert parse_duration(phrase[3:]) == expected


def test_a_clock_time_that_has_passed_today_means_tomorrow():
    due = parse_when("09:00", CAIRO, _now())

    assert due.at == datetime(2026, 12, 21, 9, 0, tzinfo=CAIRO)


def test_a_clock_time_still_to_come_means_today():
    due = parse_when("21:30", CAIRO, _now())

    assert due.at == datetime(2026, 12, 20, 21, 30, tzinfo=CAIRO)


def test_meridiem_and_tomorrow_are_read():
    assert parse_when("9:30pm", CAIRO, _now()).at == datetime(2026, 12, 20, 21, 30, tzinfo=CAIRO)
    assert parse_when("tomorrow 08:00", CAIRO, _now()).at == datetime(2026, 12, 21, 8, 0, tzinfo=CAIRO)
    assert parse_when("today 17:00", CAIRO, _now()).at == datetime(2026, 12, 20, 17, 0, tzinfo=CAIRO)


def test_an_iso_timestamp_with_an_offset_keeps_its_instant_and_shows_in_their_zone():
    due = parse_when("2026-12-21T08:00:00+00:00", CAIRO, _now())

    assert due.utc == datetime(2026, 12, 21, 8, 0, tzinfo=UTC)
    assert due.at == datetime(2026, 12, 21, 10, 0, tzinfo=CAIRO)


def test_a_naive_iso_timestamp_is_read_in_the_speakers_zone():
    due = parse_when("2026-12-21T08:00:00", CAIRO, _now())

    assert due.at == datetime(2026, 12, 21, 8, 0, tzinfo=CAIRO)
    assert due.utc == datetime(2026, 12, 21, 6, 0, tzinfo=UTC)


def test_a_time_in_the_spring_forward_gap_moves_to_the_first_minute_that_exists():
    # Cairo skips 00:00-01:00 on 2026-04-24; 00:30 never happens that day.
    at, note = resolve_wall(date(2026, 4, 24), 0, 30, CAIRO)

    assert at == datetime(2026, 4, 24, 1, 30, tzinfo=CAIRO)
    assert "01:30" in note


def test_an_hour_that_happens_twice_takes_the_first_one():
    # London repeats 01:00-02:00 on 2026-10-25; 01:30 exists twice, first as BST (+01:00).
    at, note = resolve_wall(date(2026, 10, 25), 1, 30, LONDON)

    assert at.utcoffset() == timedelta(hours=1)
    assert at.astimezone(UTC) == datetime(2026, 10, 25, 0, 30, tzinfo=UTC)
    assert note


def test_a_reminder_set_across_a_dst_change_fires_at_the_wall_clock_it_was_set_for():
    """Set the night before the change for 09:00 tomorrow: still 09:00 tomorrow, not 08:00 or 10:00."""
    night_before = datetime(2026, 10, 24, 22, 0, tzinfo=LONDON)

    due = parse_when("tomorrow 09:00", LONDON, night_before)

    assert due.at == datetime(2026, 10, 25, 9, 0, tzinfo=LONDON)
    assert due.at.utcoffset() == timedelta(0)  # GMT, after the change


def test_a_bad_phrase_is_a_readable_error_not_a_guess():
    with pytest.raises(WhenError):
        parse_when("sometime soon", CAIRO, _now())
    with pytest.raises(WhenError):
        parse_when("", CAIRO, _now())
    with pytest.raises(WhenError):
        parse_duration("a while")


def test_the_due_value_carries_both_clocks():
    due = parse_when("in 30m", CAIRO, _now())

    assert isinstance(due, Due)
    assert due.local_iso == "2026-12-20T10:30:00+02:00"
    assert due.utc_iso == "2026-12-20T08:30:00+00:00"
