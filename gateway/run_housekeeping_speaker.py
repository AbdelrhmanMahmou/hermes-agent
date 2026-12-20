"""The per-speaker chores the gateway runs on every housekeeping tick.

Each chore is one pass over every identity's own store: the reminders and prayer nudges that came
due, and the free-games digest whose hour has come. Each keeps its own failure inside itself - a
broken store is logged and the next tick retries it - so one person's file cannot stop another
person's reminder, and neither can stop the rest of the tick.
"""

from __future__ import annotations

import logging

from freegames import daily as free_games_daily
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


def housekeeping_free_games() -> None:
    """Send every speaker's due morning list from their own store, once a housekeeping tick.

    The digest is built when it is due, not when it was set, so the list he reads is the one that
    is true that morning; the tick owns the retry and the once-a-day decision, so this only keeps a
    failing store inside the chore.
    """
    free_games_daily.tick_safely()
