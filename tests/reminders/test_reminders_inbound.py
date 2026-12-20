"""The reply that answers the prayer question: recorded from the message itself."""

from datetime import UTC, datetime, timedelta

import pytest

from gateway.user_scope import Identity, UserScope
from reminders import inbound, store as store_mod

NOW = datetime(2026, 12, 20, 13, 0, tzinfo=UTC)  # 15:00 in Cairo


class _Source:
    def __init__(self, user_id="201227269960", platform="whatsapp"):
        self.platform, self.user_id = platform, user_id


class _Event:
    def __init__(self, text):
        self.text = text


@pytest.fixture
def speaker(tmp_path, monkeypatch):
    scope = UserScope(Identity("whatsapp", "201227269960", "guest"), base=tmp_path)
    monkeypatch.setattr(inbound, "UserScope", lambda identity: UserScope(identity, base=tmp_path))
    store = store_mod.ReminderStore.for_scope(scope)
    with store.edit() as data:
        data["reminders"].append({
            "id": "rmd_q", "kind": "prayer", "phase": "followup", "prayer": "dhuhr", "day": "2026-12-20",
            "status": store_mod.FIRED, "fired_at": (NOW - timedelta(minutes=40)).isoformat(),
            "text": "صليت؟", "route": {"platform": "whatsapp", "chat_id": "201227269960"},
        })
    return store


def test_a_short_yes_after_the_question_is_recorded(speaker):
    entry = inbound.record_prayer_answer(_Event("صليت"), _Source(), NOW)

    assert entry["prayer"] == "dhuhr"
    saved = speaker.load()
    assert [(item["prayer"], item["day"]) for item in saved["prayer_log"]] == [("dhuhr", "2026-12-20")]
    assert saved["reminders"][0]["answered"] == "yes"


@pytest.mark.parametrize("answer", ["ايوه", "الحمد لله", "yes", "prayed", "صليتها"])
def test_the_yes_can_be_said_a_few_ways(speaker, answer):
    assert inbound.record_prayer_answer(_Event(answer), _Source(), NOW) is not None


def test_a_no_is_remembered_but_records_no_prayer(speaker):
    assert inbound.record_prayer_answer(_Event("لسه"), _Source(), NOW) is None

    saved = speaker.load()
    assert saved["prayer_log"] == []
    assert saved["reminders"][0]["answered"] == "no"


def test_a_normal_sentence_is_not_taken_for_an_answer(speaker):
    assert inbound.record_prayer_answer(
        _Event("صليت العصر في الجامع مع أصحابي وقعدنا نتكلم كتير بعدها"), _Source(), NOW) is None
    assert speaker.load()["prayer_log"] == []


def test_an_old_question_is_not_answered_by_a_later_yes(speaker):
    assert inbound.record_prayer_answer(_Event("صليت"), _Source(), NOW + timedelta(hours=9)) is None


def test_another_speakers_yes_never_touches_this_store(speaker):
    assert inbound.record_prayer_answer(_Event("صليت"), _Source(user_id="999"), NOW) is None
    assert speaker.load()["prayer_log"] == []


def test_nothing_is_recorded_when_no_question_was_asked(tmp_path, monkeypatch):
    monkeypatch.setattr(inbound, "UserScope", lambda identity: UserScope(identity, base=tmp_path))

    assert inbound.record_prayer_answer(_Event("صليت"), _Source(), NOW) is None


def test_a_message_from_a_passer_by_creates_no_space(tmp_path, monkeypatch):
    monkeypatch.setattr(inbound, "UserScope", lambda identity: UserScope(identity, base=tmp_path))

    assert inbound.record_prayer_answer(_Event("صليت"), _Source(user_id="stranger"), NOW) is None
    assert not any(path.name.startswith("whatsapp-") for path in tmp_path.iterdir())
