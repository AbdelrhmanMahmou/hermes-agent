"""What a sentence carries, read the same way in Arabic and English.

The rules here are the ones a wrong reading would break: a day without an hour stays incomplete,
a part of the day settles am/pm without inventing an hour, and what is left over is kept so the
layer can tell a message it understood from one it only half understood.
"""

from datetime import datetime, timezone

import pytest

from awareness import meanings
from awareness.model import NEGATION, ORDINAL, RECURRENCE, REFERENCE, TIME

NOW = datetime(2026, 12, 20, 9, 40, tzinfo=timezone.utc)  # 11:40 in Cairo
CAIRO = "Africa/Cairo"


def _read(text, zone=CAIRO):
    return meanings.read(text, now=NOW, zone=zone)


def test_a_day_with_no_hour_is_a_moment_that_is_not_complete():
    for text in ("بكرة", "tomorrow", "بكره الصبح", "tomorrow morning"):
        moment = _read(text).moments[0]
        assert moment.complete is False, text
        assert moment.at is None, text


def test_a_part_of_the_day_settles_the_half_without_inventing_an_hour():
    moment = _read("٧ الصبح").moments[0]

    assert moment.complete is True
    assert moment.at.hour == 7
    assert moment.at.date().isoformat() == "2026-12-21"  # 07:00 has gone by at 11:40


def test_a_night_hour_below_five_is_the_small_hours_of_the_same_night():
    moment = _read("٢ بالليل").moments[0]

    assert (moment.at.hour, moment.at.minute) == (2, 0)


def test_a_duration_is_relative_to_now_in_his_own_zone():
    moment = _read("بعد ٣٠ دقيقة").moments[0]

    assert moment.complete is True
    assert (moment.at - NOW).total_seconds() == 30 * 60


def test_a_clock_that_has_passed_today_means_tomorrow():
    assert _read("at 7").moments[0].at.date().isoformat() == "2026-12-21"


@pytest.mark.parametrize("text, kind", [
    ("every day", "daily"),
    ("كل يوم", "daily"),
    ("يوميًا", "daily"),
    ("every monday", "weekday:0"),
    ("كل الاتنين", "weekday:0"),
    ("every month", "monthly"),
])
def test_a_repetition_is_read_in_both_scripts(text, kind):
    recurrence = _read(text).recurrence

    assert recurrence is not None
    assert recurrence.detail == kind


def test_the_cron_line_carries_his_hour_and_never_a_default_one():
    extraction = _read("كل يوم الساعة ٧")
    moment = extraction.moments[0]

    assert moment.complete is True
    assert meanings.cron("daily", moment) == "0 7 * * *"
    assert meanings.cron("weekday:1", moment) == "0 7 * * 2"


def test_a_repetition_without_an_hour_has_no_schedule_to_offer():
    extraction = _read("كل يوم الصبح")

    assert meanings.cron("daily", extraction.moments[0]) == ""


@pytest.mark.parametrize("text, kind", [
    ("it", "thing"),
    ("بيه", "thing"),
    ("the same thing", "same"),
    ("نفس الحاجة", "same"),
    ("اللي قبله", "previous"),
    ("again", "again"),
])
def test_pointing_words_are_read_as_pointing(text, kind):
    kinds = [(meaning.kind, meaning.detail) for meaning in _read(text).meanings]

    assert (REFERENCE, kind) in kinds


def test_an_ordinal_carries_which_one_it_is():
    meaning = [m for m in _read("عايز التاني").meanings if m.kind == ORDINAL][0]

    assert meaning.number == 1


def test_a_negation_is_read_where_it_is_said():
    assert [m.text for m in _read("مش عايز ده").meanings if m.kind == NEGATION] == ["مش"]
    assert [m.text for m in _read("not that one").meanings if m.kind == NEGATION] == ["not"]


def test_what_the_message_said_beyond_its_meanings_is_kept_as_residue():
    assert _read("ابعتلي نفس الحاجة على الإيميل").residue == "الايميل"
    assert _read("فكرني بيهم كل يوم").residue == ""


def test_a_whole_message_that_is_one_number_is_an_hour():
    moment = meanings.whole_moment("٧", now=NOW, zone=CAIRO)

    assert moment is not None
    assert (moment.at.hour, moment.at.minute) == (7, 0)
    assert meanings.whole_moment("تلات حاجات", now=NOW, zone=CAIRO) is None


def test_a_time_is_a_time_whatever_the_script():
    assert _read("بكرة الساعة ٧").moments[0].complete is True
    assert _read("tomorrow at 7").moments[0].complete is True
    assert _read("بكرة الساعة ٧").moments[0].at == _read("tomorrow at 7").moments[0].at
