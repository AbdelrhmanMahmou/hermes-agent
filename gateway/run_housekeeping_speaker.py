"""The per-speaker chores the gateway runs on every housekeeping tick.

Each chore is one pass over every identity's own store: the reminders and prayer nudges that came
due, and the daily brief whose moment has come. Each keeps its own failure inside itself - a
broken store is logged and the next tick retries it - so one person's file cannot stop another
person's reminder, and neither can stop the rest of the tick.
"""

from __future__ import annotations

import logging

from briefing import tick_safely as brief_tick_safely
from reminders import engine as reminders_engine

logger = logging.getLogger(__name__)


def housekeeping_reminders() -> None:
    """Fire every speaker's due reminders from their own store, once a housekeeping tick.

    A reminder that came due while the gateway was down fires on the first tick after it returns,
    marked late; the engine owns that decision, so this only keeps the failure inside the chore.
    """
    try:
        reminders_engine.tick()
    except Exception:
        logger.warning("Reminder tick failed", exc_info=True)


def housekeeping_brief() -> None:
    """Send every speaker's due brief from their own store, once a housekeeping tick.

    The brief is built when it is due, not when it was set, so what he reads is what is true that
    morning; the engine owns the retry and the once-a-day decision, so this only keeps a failing
    store inside the chore. A free-games daily setting from before the brief existed is honoured
    here as a schedule of its own - which is why this is the only place that sends it.
    """
    brief_tick_safely()
