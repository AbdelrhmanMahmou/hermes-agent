"""When a reminder is due: a spoken phrase or a timestamp, resolved to one absolute instant.

The instant is absolute (UTC) and the wall clock it came from is kept with its IANA zone, so a
daylight-saving change after the reminder was set can never move it or drop it. A wall clock that
does not exist that day (the spring-forward gap) is moved to the first minute that does, and an
hour that happens twice (the fall-back overlap) takes the first of the two; both say so in a note.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_UNIT_SECONDS = {
    "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
    "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
    "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
    "d": 86400, "day": 86400, "days": 86400,
}
_DURATION_PART = re.compile(
    r"(\d+(?:\.\d+)?)\s*(seconds?|secs?|s|minutes?|mins?|min|m|hours?|hrs?|hr|h|days?|day|d)(?![a-z])", re.IGNORECASE)
_CLOCK = re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$", re.IGNORECASE)


class WhenError(ValueError):
    """The phrase could not be read as a time."""


@dataclass(frozen=True)
class Due:
    """One resolved moment: ``at`` in the speaker's zone, and the same instant in UTC."""

    at: datetime
    zone: str
    note: str = ""

    @property
    def utc(self) -> datetime:
        return self.at.astimezone(UTC)

    @property
    def utc_iso(self) -> str:
        return self.utc.isoformat()

    @property
    def local_iso(self) -> str:
        return self.at.isoformat()


def zone_for(name: str) -> ZoneInfo:
    """The zone, by IANA name; a bad name is a readable error, never a silent UTC fallback."""
    try:
        return ZoneInfo(str(name))
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise WhenError(f"مش عارف التوقيت '{name}'. ابعت اسم IANA زي Africa/Cairo.") from None


def resolve_wall(day: date, hour: int, minute: int, zone: ZoneInfo) -> tuple[datetime, str]:
    """The aware instant for a local wall clock on ``day``, plus a note when DST made it inexact."""
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise WhenError(f"الساعة '{hour:02d}:{minute:02d}' مش وقت صحيح.")
    naive = datetime.combine(day, time(hour, minute))
    first, second = naive.replace(tzinfo=zone, fold=0), naive.replace(tzinfo=zone, fold=1)
    valid = [moment for moment in (first, second)
             if moment.astimezone(UTC).astimezone(zone).replace(tzinfo=None) == naive]
    if len(valid) == 2 and valid[0].utcoffset() != valid[1].utcoffset():
        return valid[0], "الساعة دي بتيجي مرتين يوم تغيير التوقيت؛ اتحددت على أول مرة"
    if valid:
        return valid[0], ""
    # The spring-forward gap: 02:30 never happens. Reading it through UTC lands after the change.
    landed = first.astimezone(UTC).astimezone(zone)
    return landed, f"الساعة دي مش موجودة يوم تغيير التوقيت؛ اتحجزت {landed:%H:%M}"


def parse_duration(text: str) -> timedelta:
    """``1h30m``, ``2 hours``, ``45 minutes`` and friends, as a positive timedelta."""
    parts = _DURATION_PART.findall(text or "")
    if not parts:
        raise WhenError(f"مش فاهم المدة '{text}'. مثال: in 30m، in 1h30m، in 2 hours.")
    seconds = sum(float(amount) * _UNIT_SECONDS[unit.lower()] for amount, unit in parts)
    if seconds <= 0:
        raise WhenError("المدة لازم تكون أكبر من صفر.")
    return timedelta(seconds=seconds)


def _clock_parts(match: re.Match[str]) -> tuple[int, int]:
    hour, minute, meridiem = int(match.group(1)), int(match.group(2) or 0), (match.group(3) or "").lower()
    if meridiem:
        if not 1 <= hour <= 12:
            raise WhenError(f"الساعة '{match.group(0)}' مش وقت صحيح.")
        hour = hour % 12 + (12 if meridiem == "pm" else 0)
    return hour, minute


def _from_iso(text: str, zone: ZoneInfo) -> Due:
    cleaned = text.replace("Z", "+00:00").replace("z", "+00:00")
    try:
        parsed = datetime.fromisoformat(cleaned)
    except ValueError:
        raise WhenError(f"مش فاهم الوقت '{text}'.") from None
    if parsed.tzinfo is None:
        at, note = resolve_wall(parsed.date(), parsed.hour, parsed.minute, zone)
        return Due(at, zone.key, note)
    return Due(parsed.astimezone(zone), zone.key, "")


def parse_when(when: str, zone: ZoneInfo, now: datetime) -> Due:
    """Read a when-phrase against ``now`` in ``zone``.

    Accepted: ``in 30m`` / ``in 1h30m`` / ``in 2 hours``, ``21:30`` / ``9:30pm``, ``today 17:00``,
    ``tomorrow 08:00``, and ISO 8601 with or without an offset. A bare clock time that has already
    passed today means tomorrow, which is what a person asking for "at 7" at 9pm means.
    """
    text = (when or "").strip()
    if not text:
        raise WhenError("محتاج وقت: زي 'in 30m' أو '21:30' أو '2026-12-21T08:00:00'.")
    local_now = now.astimezone(zone)

    if text.lower().startswith("in "):
        at = local_now + parse_duration(text[3:])
        return Due(at, zone.key, "")

    day, explicit_day = local_now.date(), False
    lowered = text.lower()
    for prefix, offset in (("tomorrow", 1), ("today", 0)):
        if lowered.startswith(prefix):
            day, explicit_day = local_now.date() + timedelta(days=offset), True
            text = text[len(prefix):].strip()
            if text.lower().startswith("at "):
                text = text[3:].strip()
            break

    match = _CLOCK.match(text)
    if match:
        hour, minute = _clock_parts(match)
        at, note = resolve_wall(day, hour, minute, zone)
        if not explicit_day and at <= local_now:
            at, note = resolve_wall(day + timedelta(days=1), hour, minute, zone)
        return Due(at, zone.key, note)

    if explicit_day:
        raise WhenError(f"مش فاهم الوقت '{when}'. بعد 'today'/'tomorrow' محتاج ساعة زي 08:00.")
    return _from_iso(text, zone)
