"""When the brief goes out: the hour he chose, or his own window with a different moment each day.

There is no default hour. A person either names one, or names a window and accepts that the moment
moves inside it - and then it really moves: the minute is drawn from a hash of the day and a salt
fixed for that person, so it is stable for the day (every tick agrees on it), different from
yesterday, and not a rotation between two times. Nothing is sent before its moment, and never twice
in one day.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import date, datetime, timedelta
from typing import Any, Optional

from briefing.model import zone
from freegames.daily import parse_time

FIXED, WINDOW = "fixed", "window"
MORNING = ("09:00", "12:00")
TEXTS = {
    "ar": {
        "fixed": "كل يوم الساعة {time} بتوقيت {zone}.",
        "window": "كل يوم الصبح بين {start} و{end} بتوقيت {zone}، والساعة بتختلف كل يوم.",
        "off": "البريف متوقف.",
    },
    "en": {
        "fixed": "Every day at {time} ({zone}).",
        "window": "Every morning between {start} and {end} ({zone}), at a different moment each day.",
        "off": "The brief is off.",
    },
}


def minutes(at: str) -> int:
    hour, minute = (int(part) for part in at.split(":"))
    return hour * 60 + minute


def clock(total: int) -> str:
    total %= 24 * 60
    return f"{total // 60:02d}:{total % 60:02d}"


def _draw(salt: str, identity_key: str, day: date, span: int) -> int:
    digest = hashlib.sha256(f"{salt}|{identity_key}|{day.isoformat()}".encode()).hexdigest()
    return int(digest[:8], 16) % span


def target(schedule: dict[str, Any], identity_key: str, day: date) -> Optional[str]:
    """The moment this person's brief is owed on ``day``: their hour, or today's draw in their window."""
    if (schedule.get("mode") or FIXED) == FIXED:
        return parse_time(str(schedule.get("time") or ""))
    start = parse_time(str(schedule.get("window_start") or MORNING[0]))
    end = parse_time(str(schedule.get("window_end") or MORNING[1]))
    if start is None or end is None:
        return None
    span = minutes(end) - minutes(start)
    if span <= 0:
        return start
    salt = str(schedule.get("salt") or "brief")
    offset = _draw(salt, identity_key, day, span)
    if offset == _draw(salt, identity_key, day - timedelta(days=1), span):
        # Same minute as yesterday: move it, so "random" is not a two-value rotation.
        offset = (offset + 7) % span
    return clock(minutes(start) + offset)


def due(schedule: dict[str, Any], identity_key: str, now: datetime) -> bool:
    """Whether this person's brief is owed right now: switched on, its moment passed, not sent today."""
    if not isinstance(schedule, dict) or not schedule.get("enabled"):
        return False
    local = now.astimezone(zone(str(schedule.get("timezone") or "UTC")))
    at = target(schedule, identity_key, local.date())
    if at is None:
        return False
    if local.hour * 60 + local.minute < minutes(at):
        return False
    return str(schedule.get("last_sent_day") or "") != local.date().isoformat()


def make(
    *,
    mode: str,
    timezone: str,
    language: str,
    route: dict[str, Any],
    time: Optional[str] = None,
    window: Optional[tuple[str, str]] = None,
    sources: Optional[list[str]] = None,
    session_id: str = "",
) -> dict[str, Any]:
    """A schedule the person asked for: their hour, or their window and the draw inside it."""
    schedule: dict[str, Any] = {
        "enabled": True,
        "mode": WINDOW if mode == WINDOW else FIXED,
        "timezone": timezone,
        "language": language,
        "route": route,
        "session_id": session_id,
        "sources": list(sources or ["free_games"]),
        "salt": secrets.token_hex(4),
        "attempts": 0,
        "last_sent_day": None,
        "last_sent_at": None,
    }
    if schedule["mode"] == WINDOW:
        start, end = window or MORNING
        schedule["window_start"], schedule["window_end"] = start, end
    else:
        schedule["time"] = time
    return schedule


def describe(schedule: Optional[dict[str, Any]], language: str = "ar") -> str:
    """What is set, in the person's own words."""
    words = TEXTS.get(language) or TEXTS["ar"]
    if not isinstance(schedule, dict) or not schedule.get("enabled"):
        return words["off"]
    if (schedule.get("mode") or FIXED) == FIXED:
        return words["fixed"].format(time=schedule.get("time") or "", zone=schedule.get("timezone") or "")
    return words["window"].format(
        start=schedule.get("window_start") or MORNING[0],
        end=schedule.get("window_end") or MORNING[1],
        zone=schedule.get("timezone") or "",
    )
