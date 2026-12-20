"""Firing reminders: what is due, what is late, and what the speaker hears about it.

One tick walks every identity's store under the users root, fires what has come due into the chat
the reminder was set from, and arms the next prayer pair. A reminder that came due while the bot
was off fires on the first tick after it returns, marked late, instead of disappearing - the one
thing a person asking to be reminded cannot check for themselves.
"""

from __future__ import annotations

import logging
import re
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from reminders import prayer as prayer_plan
from reminders import schedule as schedule_mod
from reminders import store as store_mod
from reminders.delivery import deliver

logger = logging.getLogger(__name__)

# A reminder this late is still worth delivering, but the speaker is told it is late.
LATE_GRACE_SECONDS = 120
# After this many failed deliveries the reminder is parked as failed rather than retried forever.
MAX_ATTEMPTS = 5
DEFAULT_INTERVAL = 20

_ARABIC = re.compile(r"[\u0600-\u06ff]")


def users_root() -> Path:
    """Where identities' own spaces live - the default base ``gateway.user_scope.UserScope`` uses."""
    from hermes_constants import get_hermes_home

    return Path(get_hermes_home()) / "users"


def speaks_arabic(record: dict[str, Any]) -> bool:
    language = str(record.get("language") or "").lower()
    if language.startswith("ar"):
        return True
    if language.startswith("en"):
        return False
    return bool(_ARABIC.search(str(record.get("text") or "")))


def late_notice(record: dict[str, Any], seconds_late: float) -> str:
    """The opening that says a reminder is late - when it was due, and by how much.

    "كان المفروض 09:00" is the honest part: after an outage the speaker needs to know the moment it
    was for, not only that it is late, or a 3am reminder read at noon looks like a 3am reminder.
    """
    due = _due_clock(record)
    size_ar = _duration(seconds_late, "دقيقة", "ساعة", "يوم")
    size_en = _duration(seconds_late, "min", "hour", "day")
    if speaks_arabic(record):
        return f"⏰ (كان المفروض {due}، متأخر {size_ar}) " if due else f"⏰ (متأخر {size_ar}) "
    return f"⏰ (was due {due}, late by {size_en}) " if due else f"⏰ (late by {size_en}) "


def _due_clock(record: dict[str, Any]) -> str:
    """The local wall clock this reminder was due at, as the speaker would read it."""
    for key in ("local_due", "due_at"):
        try:
            return datetime.fromisoformat(str(record.get(key))).strftime("%H:%M")
        except (TypeError, ValueError):
            continue
    return ""


def _duration(seconds: float, minute: str, hour: str, day: str) -> str:
    """Minutes up to 90, then hours up to 36, then days - the largest unit that reads naturally."""
    if seconds < 90 * 60:
        return f"{max(1, round(seconds / 60))} {minute}"
    if seconds < 36 * 3600:
        return f"{max(1, round(seconds / 3600))} {hour}"
    return f"{max(1, round(seconds / 86400))} {day}"


class ReminderEngine:
    """Ticks every identity's reminders and delivers the ones that are due."""

    def __init__(self, root: Optional[Path] = None, deliver_fn: Optional[Callable[[dict, str], tuple[bool, Optional[str]]]] = None,
                 now_fn: Optional[Callable[[], datetime]] = None, late_grace: int = LATE_GRACE_SECONDS):
        self.root = Path(root) if root is not None else users_root()
        self._deliver = deliver_fn or deliver
        self._now = now_fn or (lambda: datetime.now(UTC))
        self.late_grace = late_grace

    def stores(self) -> Iterable[store_mod.ReminderStore]:
        if not self.root.is_dir():
            return []
        return [store_mod.ReminderStore(path) for path in sorted(self.root.glob(f"*/utility/{store_mod.FILE_NAME}"))]

    def tick(self) -> list[dict[str, Any]]:
        """One pass: fire what is due, then keep the prayer plans armed."""
        fired: list[dict[str, Any]] = []
        now = self._now()
        for store in self.stores():
            # The same lock a tool call holds: a reminder set while this pass runs is never lost.
            with store.locked():
                data = store.load()
                if not data.get("reminders") and not prayer_plan.enabled(data):
                    continue
                changed = False
                for record in store_mod.due(data, now):
                    fired.append(self.fire(record, data, now))
                    changed = True
                if prayer_plan.enabled(data) and prayer_plan.ensure_next(data, now):
                    changed = True
                if changed:
                    store.save(data)
        return fired

    def fire(self, record: dict[str, Any], data: dict[str, Any], now: datetime) -> dict[str, Any]:
        """Deliver one due reminder and record what happened; mutates ``record``."""
        due_at = _aware(record.get("due_at"))
        seconds_late = (now - due_at).total_seconds() if due_at is not None else 0.0
        late = seconds_late > self.late_grace
        outcome: dict[str, Any] = {"id": record.get("id"), "kind": record.get("kind"), "late": late}

        if record.get("kind") == "prayer" and seconds_late > prayer_plan.STALE_AFTER_MINUTES * 60:
            # A prayer nudge hours or days stale is not a reminder any more: drop it, don't replay it.
            record["status"] = store_mod.EXPIRED
            record["expired_at"] = now.isoformat()
            return {**outcome, "delivered": False, "expired": True}

        if record.get("kind") == "prayer" and record.get("phase") == "followup" and _already_prayed(record, data):
            record["status"] = store_mod.FIRED
            record["fired_at"] = now.isoformat()
            record["skipped"] = "already recorded"
            return {**outcome, "delivered": False, "skipped": "already recorded"}

        body = (late_notice(record, seconds_late) if late else "⏰ ") + str(record.get("text") or "")
        delivered, error = self._deliver(dict(record.get("route") or {}), body)
        record["attempts"] = int(record.get("attempts") or 0) + 1
        record["late"] = late
        record["late_seconds"] = round(seconds_late)
        if delivered:
            record["status"] = store_mod.FIRED
            record["fired_at"] = now.isoformat()
            if schedule_mod.advance(record, now):
                # A rule, not a chain: the next occurrence is derived from the rule, so a long
                # outage produces one catch-up message and then the schedule continues unbroken.
                outcome["next_due"] = record["due_at"]
        else:
            record["last_error"] = error
            if record["attempts"] >= MAX_ATTEMPTS:
                record["status"] = store_mod.FAILED
            logger.warning("reminder %s not delivered (%s), attempt %s",
                           record.get("id"), error, record["attempts"])
        return {**outcome, "delivered": delivered, "error": error}

    def start(self, stop_event: threading.Event, interval: int = DEFAULT_INTERVAL) -> None:
        """Tick immediately (catching up what came due while off), then on a cadence."""
        while not stop_event.is_set():
            try:
                self.tick()
            except BaseException:  # a bad store must not end the ticker
                logger.error("reminder tick failed", exc_info=True)
            stop_event.wait(interval)


def _aware(value: Any) -> Optional[datetime]:
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _already_prayed(record: dict[str, Any], data: dict[str, Any]) -> bool:
    """Whether this prayer is already recorded for that day, so the question is redundant."""
    prayer, day = record.get("prayer"), record.get("day")
    if not prayer or not day:
        return False
    return any(entry.get("prayer") == prayer and entry.get("day") == day
               for entry in data.get("prayer_log") or [])


_ENGINE: Optional[ReminderEngine] = None
_ENGINE_LOCK = threading.Lock()


def engine() -> ReminderEngine:
    """The process-wide engine the gateway tick drives."""
    global _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is None:
            _ENGINE = ReminderEngine()
        return _ENGINE


def tick() -> list[dict[str, Any]]:
    """One gateway tick; safe to call from the housekeeping thread."""
    return engine().tick()
