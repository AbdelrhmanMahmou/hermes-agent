"""The tick that fires reminders: on time, late after an outage, and never twice."""

import threading
import time
from datetime import UTC, datetime, timedelta

from gateway.user_scope import Identity, UserScope
from reminders import engine as engine_mod
from reminders import store as store_mod

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


def _store(tmp_path, user_id="111"):
    scope = UserScope(Identity("whatsapp", user_id, "guest"), base=tmp_path)
    return store_mod.ReminderStore.for_scope(scope)


def _armed(store, *, due_at, text="اتصل بأمك", reminder_id="rmd_1", **extra):
    record = {"id": reminder_id, "kind": "timer", "text": text, "language": "ar",
              "status": store_mod.PENDING, "due_at": due_at.isoformat(), "attempts": 0,
              "route": {"platform": "whatsapp", "chat_id": "111"}, **extra}
    with store.edit() as data:
        data["reminders"].append(record)
    return record


class _Deliveries:
    def __init__(self, ok=True, error=None):
        self.sent, self.ok, self.error = [], ok, error

    def __call__(self, route, text):
        self.sent.append((route, text))
        return self.ok, self.error


def test_a_due_reminder_is_delivered_once_and_marked_fired(tmp_path):
    store = _store(tmp_path)
    _armed(store, due_at=NOW - timedelta(seconds=30))
    deliveries = _Deliveries()
    engine = engine_mod.ReminderEngine(root=tmp_path, deliver_fn=deliveries, now_fn=lambda: NOW)

    fired = engine.tick()

    assert [entry["delivered"] for entry in fired] == [True]
    assert deliveries.sent == [({"platform": "whatsapp", "chat_id": "111"}, "⏰ اتصل بأمك")]
    saved = store.load()["reminders"][0]
    assert saved["status"] == store_mod.FIRED and saved["late"] is False
    assert engine.tick() == []


def test_a_reminder_that_came_due_while_the_bot_was_off_fires_on_return_and_says_it_is_late(tmp_path):
    store = _store(tmp_path)
    _armed(store, due_at=NOW - timedelta(hours=3))
    deliveries = _Deliveries()
    engine = engine_mod.ReminderEngine(root=tmp_path, deliver_fn=deliveries, now_fn=lambda: NOW)

    engine.tick()

    _route, text = deliveries.sent[0]
    assert "متأخر 3 ساعة" in text
    assert text.endswith("اتصل بأمك")
    assert store.load()["reminders"][0]["late"] is True


def test_the_late_note_uses_the_largest_unit_that_reads(tmp_path):
    for hours, expected in ((2, "ساعة"), (48, "يوم")):
        store = _store(tmp_path, user_id=f"late-{hours}")
        _armed(store, due_at=NOW - timedelta(hours=hours))
        deliveries = _Deliveries()
        engine_mod.ReminderEngine(root=tmp_path, deliver_fn=deliveries, now_fn=lambda: NOW).tick()
        assert expected in deliveries.sent[0][1], deliveries.sent[0][1]


def test_an_english_reminder_gets_an_english_late_note(tmp_path):
    store = _store(tmp_path)
    _armed(store, due_at=NOW - timedelta(minutes=20), text="call the dentist", language="en")
    deliveries = _Deliveries()
    engine_mod.ReminderEngine(root=tmp_path, deliver_fn=deliveries, now_fn=lambda: NOW).tick()

    assert deliveries.sent[0][1].startswith("⏰ (was due ")
    assert "late by 20 min" in deliveries.sent[0][1]


def test_a_failed_delivery_stays_pending_and_is_parked_after_the_last_attempt(tmp_path):
    store = _store(tmp_path)
    _armed(store, due_at=NOW - timedelta(minutes=1))
    deliveries = _Deliveries(ok=False, error="telegram is not configured")
    engine = engine_mod.ReminderEngine(root=tmp_path, deliver_fn=deliveries, now_fn=lambda: NOW)

    for _ in range(engine_mod.MAX_ATTEMPTS):
        engine.tick()

    saved = store.load()["reminders"][0]
    assert saved["status"] == store_mod.FAILED
    assert saved["attempts"] == engine_mod.MAX_ATTEMPTS
    assert "not configured" in saved["last_error"]


def test_the_prayer_question_is_skipped_when_he_already_recorded_that_prayer(tmp_path):
    store = _store(tmp_path)
    _armed(store, due_at=NOW - timedelta(minutes=1), kind="prayer", phase="followup",
                    prayer="dhuhr", day="2026-12-20")
    with store.edit() as data:
        data["prayer_log"].append({"prayer": "dhuhr", "day": "2026-12-20"})
    deliveries = _Deliveries()

    engine_mod.ReminderEngine(root=tmp_path, deliver_fn=deliveries, now_fn=lambda: NOW).tick()

    assert deliveries.sent == []
    saved = store.load()["reminders"][0]
    assert saved["status"] == store_mod.FIRED and saved["skipped"] == "already recorded"


def test_the_ticker_thread_fires_a_short_timer_end_to_end(tmp_path):
    """The real engine loop, a real store, a real thread: a timer two seconds out actually fires."""
    store = _store(tmp_path)
    _armed(store, due_at=datetime.now(UTC) + timedelta(seconds=2), text="الشاي جاهز")
    deliveries = _Deliveries()
    engine = engine_mod.ReminderEngine(root=tmp_path, deliver_fn=deliveries)
    stop = threading.Event()
    thread = threading.Thread(target=engine.start, args=(stop, 1), daemon=True)

    thread.start()
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and not deliveries.sent:
        time.sleep(0.2)
    stop.set()
    thread.join(timeout=5)

    assert deliveries.sent, "the timer never fired"
    assert "الشاي جاهز" in deliveries.sent[0][1]
    assert store.load()["reminders"][0]["status"] == store_mod.FIRED


def test_a_prayer_nudge_from_a_long_outage_is_dropped_not_replayed(tmp_path):
    store = _store(tmp_path)
    _armed(store, due_at=NOW - timedelta(hours=5), kind="prayer", phase="nudge", prayer="dhuhr", day="2026-12-20")
    deliveries = _Deliveries()

    fired = engine_mod.ReminderEngine(root=tmp_path, deliver_fn=deliveries, now_fn=lambda: NOW).tick()

    assert deliveries.sent == []
    assert fired[0]["expired"] is True
    assert store.load()["reminders"][0]["status"] == store_mod.EXPIRED


def test_a_timer_from_the_same_outage_is_still_delivered_late(tmp_path):
    store = _store(tmp_path)
    _armed(store, due_at=NOW - timedelta(hours=5))
    deliveries = _Deliveries()

    engine_mod.ReminderEngine(root=tmp_path, deliver_fn=deliveries, now_fn=lambda: NOW).tick()

    assert deliveries.sent and "متأخر" in deliveries.sent[0][1]


def _daily(store, *, due_at, text="اشرب مية", zone="Africa/Cairo", time="07:00"):
    from zoneinfo import ZoneInfo
    from reminders import schedule as schedule_mod
    rule = schedule_mod.normalize_rule({"kind": "daily", "time": time}, zone=zone)
    record = {"id": "rmd_daily", "kind": "timer", "text": text, "language": "ar",
              "status": store_mod.PENDING, "due_at": due_at.isoformat(), "attempts": 0,
              "repeat": rule, "timezone": zone,
              "local_due": due_at.astimezone(ZoneInfo(zone)).isoformat(),
              "route": {"platform": "whatsapp", "chat_id": "111"}}
    with store.edit() as data:
        data["reminders"].append(record)
    return record


def test_a_rule_fires_and_arms_its_own_next_occurrence(tmp_path):
    store = _store(tmp_path)
    _daily(store, due_at=datetime(2026, 12, 20, 5, 0, tzinfo=UTC))  # 07:00 Cairo
    deliveries = _Deliveries()

    fired = engine_mod.ReminderEngine(root=tmp_path, deliver_fn=deliveries, now_fn=lambda: NOW).tick()

    assert len(deliveries.sent) == 1
    saved = store.load()["reminders"][0]
    assert saved["status"] == store_mod.PENDING  # still alive, waiting for tomorrow
    assert saved["local_due"].startswith("2026-12-21T07:00")
    assert fired[0]["next_due"] == saved["due_at"]


def test_a_long_outage_on_a_daily_rule_is_one_catch_up_not_a_burst(tmp_path):
    store = _store(tmp_path)
    _daily(store, due_at=datetime(2026, 12, 10, 5, 0, tzinfo=UTC))  # ten days of missed mornings
    deliveries = _Deliveries()

    engine_mod.ReminderEngine(root=tmp_path, deliver_fn=deliveries, now_fn=lambda: NOW).tick()

    assert len(deliveries.sent) == 1
    assert "كان المفروض 07:00" in deliveries.sent[0][1]
    assert store.load()["reminders"][0]["local_due"].startswith("2026-12-21T07:00")
