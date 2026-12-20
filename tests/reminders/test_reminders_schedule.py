"""Rules: daily, weekly, weekdays, every N days - and what a DST change does to them."""

from datetime import UTC, date, datetime, timedelta

import pytest

from reminders import schedule

CAIRO = "Africa/Cairo"
LONDON = "Europe/London"


def _local(zone, *parts):
    from zoneinfo import ZoneInfo
    return datetime(*parts, tzinfo=ZoneInfo(zone))


def test_daily_is_the_next_time_that_clock_comes_round():
    rule = schedule.normalize_rule({"kind": "daily", "time": "07:00"}, zone=CAIRO)

    assert schedule.next_after(rule, _local(CAIRO, 2026, 12, 20, 10, 0)) == _local(CAIRO, 2026, 12, 21, 7, 0)


def test_weekly_names_its_days_and_skips_the_others():
    rule = schedule.normalize_rule({"kind": "weekly", "time": "08:00", "days": ["mon"]}, zone=CAIRO)
    sunday = _local(CAIRO, 2026, 12, 20, 12, 0)  # a Sunday

    assert schedule.next_after(rule, sunday) == _local(CAIRO, 2026, 12, 21, 8, 0)  # Monday


def test_weekdays_skip_the_weekend():
    rule = schedule.normalize_rule({"kind": "weekdays", "time": "08:00"}, zone=CAIRO)
    friday_noon = _local(CAIRO, 2026, 12, 25, 12, 0)

    assert schedule.next_after(rule, friday_noon) == _local(CAIRO, 2026, 12, 28, 8, 0)  # Monday


def test_every_n_days_counts_from_its_anchor():
    rule = schedule.normalize_rule({"kind": "every_days", "time": "09:00", "every": 3,
                                    "anchor": "2026-12-20"}, zone=CAIRO)

    assert schedule.next_after(rule, _local(CAIRO, 2026, 12, 20, 12, 0)) == _local(CAIRO, 2026, 12, 23, 9, 0)


def test_a_daily_time_follows_the_clock_forward_into_daylight_saving():
    # Cairo springs forward at 00:00 on 2026-04-24: 00:30 that day does not exist.
    rule = schedule.normalize_rule({"kind": "daily", "time": "00:30"}, zone=CAIRO)

    upcoming = schedule.next_after(rule, _local(CAIRO, 2026, 4, 23, 10, 0))

    assert upcoming == _local(CAIRO, 2026, 4, 24, 1, 30)
    assert upcoming.utcoffset() == timedelta(hours=3)


def test_a_daily_time_follows_the_clock_back_out_of_daylight_saving():
    # London falls back at 02:00 on 2026-10-25; 09:00 is 09:00 GMT that day, not 09:00 BST.
    rule = schedule.normalize_rule({"kind": "daily", "time": "09:00"}, zone=LONDON)

    upcoming = schedule.next_after(rule, _local(LONDON, 2026, 10, 24, 22, 0))

    assert upcoming == _local(LONDON, 2026, 10, 25, 9, 0)
    assert upcoming.utcoffset() == timedelta(0)


def test_and_forward_again_in_the_spring():
    rule = schedule.normalize_rule({"kind": "daily", "time": "09:00"}, zone=LONDON)

    upcoming = schedule.next_after(rule, _local(LONDON, 2027, 3, 27, 22, 0))

    assert upcoming == _local(LONDON, 2027, 3, 28, 9, 0)
    assert upcoming.utcoffset() == timedelta(hours=1)


@pytest.mark.parametrize("rule, missing", [
    ({"kind": "daily"}, ("time",)),
    ({"time": "07:00"}, ("kind",)),
    ({"kind": "weekly", "time": "07:00"}, ("days",)),
    ({"kind": "every_days", "time": "07:00"}, ("every",)),
    ({"kind": "monthly", "time": "07:00"}, ("kind",)),
])
def test_an_incomplete_rule_is_refused_and_names_what_is_missing(rule, missing):
    with pytest.raises(schedule.SpecRefused) as refusal:
        schedule.normalize_rule(rule, zone=CAIRO)

    assert set(missing) <= set(refusal.value.missing)


def test_a_field_the_rule_does_not_know_is_refused_not_ignored():
    with pytest.raises(schedule.SpecRefused) as refusal:
        schedule.normalize_rule({"kind": "daily", "time": "07:00", "on": "fridays"}, zone=CAIRO)

    assert "on" in refusal.value.missing


def test_the_rule_reads_back_in_his_own_words():
    daily = schedule.normalize_rule({"kind": "daily", "time": "07:00"}, zone=CAIRO)
    weekly = schedule.normalize_rule({"kind": "weekly", "time": "18:00", "days": ["fri"]}, zone=CAIRO)

    assert schedule.describe(daily, "ar") == "كل يوم الساعة 07:00"
    assert "الجمعة" in schedule.describe(weekly, "ar")
    assert schedule.describe(daily, "en") == "every day at 07:00"


def test_a_record_carries_the_rule_and_its_first_moment():
    record = schedule.build_record(text="اشرب مية", zone=CAIRO, route={"platform": "whatsapp", "chat_id": "1"},
                                   identity={"key": "k"}, now=_local(CAIRO, 2026, 12, 20, 10, 0),
                                   repeat={"kind": "daily", "time": "07:00"})

    assert record["repeat"]["kind"] == "daily"
    assert record["local_due"] == "2026-12-21T07:00:00+02:00"
    assert record["status"] == "pending"


def test_a_spec_with_both_a_moment_and_a_rule_is_refused():
    with pytest.raises(schedule.SpecRefused):
        schedule.build_record(text="x", zone=CAIRO, route={}, identity={},
                              now=datetime(2026, 12, 20, 10, 0, tzinfo=UTC),
                              when="in 1h", repeat={"kind": "daily", "time": "07:00"})


def test_a_spec_with_neither_is_refused():
    with pytest.raises(schedule.SpecRefused) as refusal:
        schedule.build_record(text="x", zone=CAIRO, route={}, identity={},
                              now=datetime(2026, 12, 20, 10, 0, tzinfo=UTC))

    assert set(refusal.value.missing) == {"when", "repeat"}


def test_advancing_a_rule_keeps_the_occurrence_it_left_behind():
    from datetime import UTC as _UTC
    record = schedule.build_record(text="x", zone=CAIRO, route={}, identity={},
                                   now=_local(CAIRO, 2026, 12, 20, 10, 0),
                                   repeat={"kind": "daily", "time": "07:00"})
    first_due = record["local_due"]
    record["fired_at"] = _local(CAIRO, 2026, 12, 21, 7, 1).astimezone(_UTC).isoformat()

    assert schedule.advance(record, _local(CAIRO, 2026, 12, 21, 7, 1)) is True

    assert record["history"][-1]["due_at"] == first_due
    assert record["status"] == "pending"
    assert record["local_due"].startswith("2026-12-22T07:00")
