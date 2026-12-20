"""A prayer sequence that keeps going: fire the pair, and the next prayer is armed by itself."""

from datetime import UTC, datetime, timedelta

from gateway.user_scope import Identity, UserScope
from reminders import engine as engine_mod
from reminders import prayer as prayer_plan
from reminders import store as store_mod


def _store(tmp_path, user_id="111"):
    return store_mod.ReminderStore.for_scope(UserScope(Identity("whatsapp", user_id, "guest"), base=tmp_path))


def _plan(store, route=None):
    plan = prayer_plan.plan_from(city="cairo", route=route or {"platform": "whatsapp", "chat_id": "111"})
    with store.edit() as data:
        data["prayer"] = plan
        data["identity"] = {"key": "whatsapp-111"}
    return plan


class _Sent:
    def __init__(self):
        self.messages = []

    def __call__(self, route, text):
        self.messages.append(text)
        return True, None


def test_what_a_previous_run_armed_fires_after_a_restart(tmp_path):
    store = _store(tmp_path)
    _plan(store)
    armed_at = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
    with store.edit() as data:
        prayer_plan.ensure_next(data, armed_at)
    sent = _Sent()
    # A brand-new engine, as a restarted gateway builds: nothing in memory, everything on disk.
    restarted = engine_mod.ReminderEngine(root=tmp_path, deliver_fn=sent, now_fn=lambda: armed_at + timedelta(minutes=35))

    restarted.tick()

    assert len(sent.messages) == 1 and "الظهر" in sent.messages[0]
    statuses = [(record["phase"], record["status"]) for record in store.load()["reminders"]]
    assert ("nudge", store_mod.FIRED) in statuses


def test_firing_one_prayer_arms_the_next(tmp_path):
    store = _store(tmp_path)
    _plan(store)
    before = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)  # 11:00 Cairo, before dhuhr
    with store.edit() as data:
        prayer_plan.ensure_next(data, before)
    sent = _Sent()
    after_dhuhr = before + timedelta(hours=2)  # 13:00 Cairo, after dhuhr and its follow-up

    engine_mod.ReminderEngine(root=tmp_path, deliver_fn=sent, now_fn=lambda: after_dhuhr).tick()

    pending = store_mod.pending(store.load())
    assert {record["prayer"] for record in pending if record["kind"] == "prayer"} == {"asr"}
    assert all(record["key"].startswith("prayer:2026-12-20:asr") for record in pending)
    assert len(sent.messages) == 2  # the late dhuhr nudge and its question, both delivered and marked
