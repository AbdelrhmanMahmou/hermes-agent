"""Prayer nudges: the speaker's own city and method, the next adhan, and the pair around it."""

from datetime import UTC, date, datetime, timedelta

import pytest

from reminders import prayer as prayer_plan


def test_a_known_city_brings_its_own_zone_method_and_coordinates():
    plan = prayer_plan.plan_from(city="Alexandria")

    assert plan["timezone"] == "Africa/Cairo"
    assert plan["method"] == "egyptian"
    assert plan["latitude"] == pytest.approx(31.2001)
    assert plan["lead_minutes"] == prayer_plan.DEFAULT_LEAD_MINUTES


def test_a_gulf_city_is_not_calculated_as_cairo():
    riyadh = prayer_plan.plan_from(city="riyadh")
    cairo = prayer_plan.plan_from(city="cairo")

    assert riyadh["timezone"] == "Asia/Riyadh"
    assert riyadh["method"] == "umm_al_qura"
    assert prayer_plan.times_for(riyadh, date(2026, 12, 20)) != prayer_plan.times_for(cairo, date(2026, 12, 20))


def test_an_unknown_city_needs_coordinates_and_says_so():
    with pytest.raises(ValueError):
        prayer_plan.plan_from(city="atlantis")

    plan = prayer_plan.plan_from(city="somewhere", latitude=30.0, longitude=31.0, timezone="Africa/Cairo")

    assert plan["latitude"] == 30.0 and plan["timezone"] == "Africa/Cairo"


def test_the_next_prayer_is_the_first_adhan_after_now():
    plan = prayer_plan.plan_from(city="cairo")
    now = datetime(2026, 12, 20, 9, 0, tzinfo=UTC).astimezone(prayer_plan.zone_for("Africa/Cairo"))

    upcoming = prayer_plan.next_slot(plan, now)

    assert upcoming["prayer"] == "dhuhr"
    assert upcoming["day"] == "2026-12-20"
    assert upcoming["adhan"].strftime("%H:%M") == prayer_plan.times_for(plan, date(2026, 12, 20))["dhuhr"]


def test_the_pair_is_armed_around_the_adhan_and_armed_only_once():
    plan = prayer_plan.plan_from(city="cairo")
    now = datetime(2026, 12, 20, 9, 0, tzinfo=UTC).astimezone(prayer_plan.zone_for("Africa/Cairo"))
    data = {"prayer": plan, "reminders": [], "identity": {"key": "k"}}

    first = prayer_plan.ensure_next(data, now)
    again = prayer_plan.ensure_next(data, now)

    assert [record["phase"] for record in first] == ["nudge", "followup"]
    assert again == []
    adhan = prayer_plan.slot(plan, date(2026, 12, 20), "dhuhr")
    nudge = datetime.fromisoformat(first[0]["due_at"])
    followup = datetime.fromisoformat(first[1]["due_at"])
    assert adhan - nudge == timedelta(minutes=plan["lead_minutes"])
    assert followup - adhan == timedelta(minutes=plan["follow_up_minutes"])


def test_a_nudge_whose_moment_already_passed_is_not_armed_but_the_question_is():
    plan = prayer_plan.plan_from(city="cairo", lead_minutes=30)
    adhan = prayer_plan.slot(plan, date(2026, 12, 20), "dhuhr")
    now = adhan - timedelta(minutes=10)
    data = {"prayer": plan, "reminders": [], "identity": {"key": "k"}}

    armed = prayer_plan.ensure_next(data, now)

    assert [record["phase"] for record in armed] == ["followup"]


def test_the_wording_is_in_the_plans_language():
    plan_ar = prayer_plan.plan_from(city="cairo", language="ar")
    plan_en = prayer_plan.plan_from(city="cairo", language="en")
    adhan = prayer_plan.slot(plan_ar, date(2026, 12, 20), "maghrib")

    assert "المغرب" in prayer_plan.texts(plan_ar, "maghrib", adhan)["nudge"]
    assert "Maghrib" in prayer_plan.texts(plan_en, "maghrib", adhan)["nudge"]


def test_a_plan_that_is_off_arms_nothing():
    data = {"prayer": {"enabled": False}, "reminders": []}

    assert prayer_plan.ensure_next(data, datetime(2026, 12, 20, 10, 0, tzinfo=UTC)) == []
