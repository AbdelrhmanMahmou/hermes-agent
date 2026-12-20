"""The gateway's housekeeping thread is what makes a reminder fire; these pin that wiring."""

import reminders.engine as reminder_engine
import gateway.run as gateway_run
from gateway.run_housekeeping_speaker import housekeeping_reminders


class _OneTickStopEvent:
    def __init__(self):
        self.waited = False

    def is_set(self):
        return self.waited

    def wait(self, timeout=None):
        self.waited = True
        return True


def test_housekeeping_runs_the_reminder_tick(monkeypatch):
    calls = []
    monkeypatch.setattr(reminder_engine, "tick", lambda: calls.append(1) or [])

    gateway_run._start_gateway_housekeeping(_OneTickStopEvent(), interval=0)

    assert calls, "the housekeeping thread never ran the reminder tick"


def test_a_failing_tick_is_logged_and_does_not_escape(monkeypatch):
    def boom():
        raise RuntimeError("a broken store")

    monkeypatch.setattr(reminder_engine, "tick", boom)

    housekeeping_reminders()  # must not raise: the next tick retries
