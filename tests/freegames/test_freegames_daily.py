"""The morning list is one person's own, sent once a day, at the hour they chose."""

from datetime import UTC, datetime

import pytest

from freegames import daily as daily_mod
from freegames.aggregate import Report
from freegames.model import KEEP, SAID_KEEP, Offer, SourceResult
from gateway.user_scope import Identity, UserScope

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)


def _report() -> Report:
    offer = Offer(
        "Epic Games", "1000xRESIST", KEEP, SAID_KEEP,
        "https://store.epicgames.com/en-US/p/1000xresist-fd0537", "epic",
        ends_at="2026-12-20T16:00:00.000Z",
    )
    return Report(offers=(offer,), sources=(SourceResult("epic", True, 1),), discounts=(), generated_at=NOW)


def _seed(tmp_path, *, user="42", role="owner", time="07:00", zone="Africa/Cairo"):
    scope = UserScope(Identity("telegram", user, role), base=tmp_path)
    store = daily_mod.DailyStore.for_scope(scope)
    with store.edit() as data:
        data["identity"] = {"platform": "telegram", "user_id": user, "role": role}
        data["daily"] = {
            "enabled": True,
            "time": time,
            "timezone": zone,
            "language": "ar",
            "route": {"platform": "telegram", "chat_id": user, "thread_id": None},
            "attempts": 0,
        }
    return store


@pytest.mark.parametrize(
    "typed, expected",
    [("07:00", "07:00"), ("7", "07:00"), ("7:05", "07:05"), ("7 pm", "19:00"), ("12 am", "00:00"), ("12 pm", "12:00")],
)
def test_a_time_is_read_the_way_people_type_it(typed, expected):
    assert daily_mod.parse_time(typed) == expected


@pytest.mark.parametrize("typed", ["", "tomorrow", "25:00", "10:75", "بكرة"])
def test_what_is_not_a_time_is_not_guessed(typed):
    assert daily_mod.parse_time(typed) is None


def test_nothing_is_sent_before_the_hour(tmp_path):
    store = _seed(tmp_path, time="18:00")
    assert daily_mod.due(store.load(), NOW) is False  # 09:00 UTC is 11:00 in Cairo


def test_the_list_is_owed_once_the_hour_has_come(tmp_path):
    store = _seed(tmp_path, time="07:00")
    assert daily_mod.due(store.load(), NOW) is True


def test_it_is_sent_once_a_day(tmp_path):
    store = _seed(tmp_path, time="07:00")
    sent = daily_mod.tick(tmp_path, now=NOW, collect_fn=_report, deliver_fn=lambda route, text: (True, None))
    assert len(sent) == 1
    assert sent[0]["delivered"] is True
    assert "1000xRESIST" in sent[0]["text"]
    assert daily_mod.tick(tmp_path, now=NOW, collect_fn=_report, deliver_fn=lambda route, text: (True, None)) == []
    assert store.load()["daily"]["last_sent_day"] == "2026-12-20"


def test_each_person_gets_their_own_and_nobody_elses(tmp_path):
    _seed(tmp_path, user="42", time="07:00")
    other = _seed(tmp_path, user="77", role="guest", time="20:00")
    delivered = []
    daily_mod.tick(
        tmp_path,
        now=NOW,
        collect_fn=_report,
        deliver_fn=lambda route, text: (delivered.append(route["chat_id"]) or (True, None)),
    )
    assert delivered == ["42"]
    assert other.load()["daily"].get("last_sent_day") is None


def test_a_failed_send_is_retried_then_stops_for_the_day(tmp_path):
    store = _seed(tmp_path, time="07:00")
    attempts = []

    def failing(route, text):
        attempts.append(1)
        return False, "the sender did not confirm delivery"

    for _ in range(daily_mod.MAX_ATTEMPTS + 1):
        daily_mod.tick(tmp_path, now=NOW, collect_fn=_report, deliver_fn=failing)
    assert len(attempts) == daily_mod.MAX_ATTEMPTS
    assert store.load()["daily"]["last_sent_day"] == "2026-12-20"
    assert store.load()["daily"]["last_error"] == "the sender did not confirm delivery"


def test_the_digest_is_built_when_it_is_due_not_when_it_was_set(tmp_path):
    _seed(tmp_path, time="07:00")
    reads = []

    def counting():
        reads.append(1)
        return _report()

    daily_mod.tick(tmp_path, now=NOW, collect_fn=counting, deliver_fn=lambda route, text: (True, None))
    assert len(reads) == 1
