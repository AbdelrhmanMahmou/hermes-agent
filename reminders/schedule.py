"""A schedule becomes a reminder record: strictly, and with its next moment already worked out.

Two ways in: one moment, or a rule - daily, weekly, weekdays, every N days. A rule is stored as the
rule itself, so a restart or a clock change re-derives the next occurrence from the speaker's own
wall clock instead of replaying a chain of one-shots that would drift off it.

The spec is read strictly: a field it needs but does not have is refused by name, and a field it
does not know is refused rather than ignored. Guessing a schedule is how someone gets woken at 3am.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any, Optional

from reminders.parse import WhenError, parse_when, resolve_wall, zone_for

KINDS = ("daily", "weekly", "weekdays", "every_days")
WEEKDAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_RULE_FIELDS = frozenset({"kind", "time", "days", "every", "anchor"})


class SpecRefused(ValueError):
    """A schedule that cannot be created as written; ``missing`` names what the spec lacks."""

    def __init__(self, reason: str, missing: tuple[str, ...] = ()):
        self.reason, self.missing = reason, tuple(missing)
        super().__init__(reason)


def _clock(value: Any) -> tuple[int, int]:
    """``"HH:MM"`` (or ``"H:MM"``) as a pair of integers."""
    text = str(value or "").strip()
    parts = text.split(":")
    if len(parts) != 2 or not all(part.isdigit() for part in parts):
        raise SpecRefused(f"مش فاهم وقت التكرار '{value}'. ابعت 'HH:MM' زي 07:30.", ("time",))
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise SpecRefused(f"الوقت '{value}' مش وقت صحيح.", ("time",))
    return hour, minute


def _weekdays(value: Any) -> list[int]:
    if value is None:
        raise SpecRefused("التكرار الأسبوعي محتاج الأيام.", ("days",))
    items = value if isinstance(value, (list, tuple)) else [value]
    days: list[int] = []
    for item in items:
        if isinstance(item, int) and 0 <= item <= 6:
            days.append(item)
            continue
        name = str(item).strip().lower()[:3]
        if name not in WEEKDAY_NAMES:
            raise SpecRefused(f"مش فاهم اليوم '{item}'. استخدم mon..sun أو 0..6.", ("days",))
        days.append(WEEKDAY_NAMES.index(name))
    if not days:
        raise SpecRefused("التكرار الأسبوعي محتاج يوم واحد على الأقل.", ("days",))
    return sorted(set(days))


def normalize_rule(rule: Any, *, zone: str, today: Optional[date] = None) -> dict[str, Any]:
    """A rule, checked and completed; refuses what it cannot read instead of filling it in."""
    if not isinstance(rule, dict):
        raise SpecRefused("التكرار لازم يوصف بحقول: kind و time.", ("kind", "time"))
    unknown = sorted(set(rule) - _RULE_FIELDS)
    if unknown:
        raise SpecRefused("حقول مش معروفة في التكرار: " + ", ".join(unknown) + ".", tuple(unknown))
    kind = str(rule.get("kind") or "").strip().lower()
    # Name everything the rule is missing at once: a caller fixing one field at a time is a caller
    # who will guess at the rest.
    missing: list[str] = []
    if not kind:
        missing.append("kind")
    if not str(rule.get("time") or "").strip():
        missing.append("time")
    if kind == "weekly" and rule.get("days") in (None, [], ()):
        missing.append("days")
    if kind == "every_days" and rule.get("every") is None:
        missing.append("every")
    if missing:
        raise SpecRefused("التكرار ناقص: " + ", ".join(missing) + ".", tuple(missing))
    if kind not in KINDS:
        raise SpecRefused(f"نوع تكرار مش معروف '{rule.get('kind')}'. المتاح: {', '.join(KINDS)}.", ("kind",))
    hour, minute = _clock(rule.get("time"))
    normalized: dict[str, Any] = {"kind": kind, "time": f"{hour:02d}:{minute:02d}", "zone": zone}
    if kind == "weekly":
        normalized["days"] = _weekdays(rule.get("days"))
    if kind == "every_days":
        every = rule.get("every")
        if not isinstance(every, int) or every < 1:
            raise SpecRefused("'every_days' محتاج 'every' عدد أيام صحيح 1 أو أكثر.", ("every",))
        anchor = rule.get("anchor")
        if anchor is None:
            anchor = (today or date.today()).isoformat()
        try:
            normalized["anchor"] = date.fromisoformat(str(anchor)).isoformat()
        except ValueError:
            raise SpecRefused(f"مش فاهم تاريخ البداية '{anchor}'. ابعت YYYY-MM-DD.", ("anchor",)) from None
        normalized["every"] = every
    return normalized


def _matches(rule: dict[str, Any], day: date) -> bool:
    kind = rule["kind"]
    if kind == "daily":
        return True
    if kind == "weekdays":
        return day.weekday() < 5
    if kind == "weekly":
        return day.weekday() in rule["days"]
    if kind == "every_days":
        anchor = date.fromisoformat(rule["anchor"])
        return (day - anchor).days >= 0 and (day - anchor).days % rule["every"] == 0
    return False


def next_after(rule: dict[str, Any], after: datetime) -> datetime:
    """The first moment this rule names after ``after``, on the speaker's own wall clock.

    Each candidate is resolved through the zone's own offset for that day, so a daily 07:00 stays
    07:00 across a DST change - moving an hour either way - instead of drifting by the offset.
    """
    zone = zone_for(rule["zone"])
    local = after.astimezone(zone)
    hour, minute = _clock(rule["time"])
    for offset in range(800):
        day = local.date() + timedelta(days=offset)
        if not _matches(rule, day):
            continue
        moment, _note = resolve_wall(day, hour, minute, zone)
        if moment > local:
            return moment
    raise SpecRefused("القاعدة دي مبتجيبش وقت في السنتين الجايين.")


def describe(rule: dict[str, Any], language: str = "ar") -> str:
    """A short reading of the rule, for the answer the speaker gets back."""
    time = rule["time"]
    if language.startswith("en"):
        if rule["kind"] == "daily":
            return f"every day at {time}"
        if rule["kind"] == "weekdays":
            return f"every weekday at {time}"
        if rule["kind"] == "weekly":
            return "every " + ", ".join(WEEKDAY_NAMES[day] for day in rule["days"]) + f" at {time}"
        return f"every {rule['every']} days at {time}"
    if rule["kind"] == "daily":
        return f"كل يوم الساعة {time}"
    if rule["kind"] == "weekdays":
        return f"أيام الأسبوع الساعة {time}"
    if rule["kind"] == "weekly":
        names = {"mon": "الاتنين", "tue": "التلات", "wed": "الأربع", "thu": "الخميس",
                 "fri": "الجمعة", "sat": "السبت", "sun": "الحد"}
        return "كل " + " و".join(names[WEEKDAY_NAMES[day]] for day in rule["days"]) + f" الساعة {time}"
    return f"كل {rule['every']} يوم الساعة {time}"


def build_record(*, text: str, zone: str, route: dict[str, Any], identity: dict[str, Any],
                 now: datetime, when: str = "", repeat: Optional[dict[str, Any]] = None,
                 language: str = "ar", reminder_id: str = "") -> dict[str, Any]:
    """One reminder record from a spec: exactly what it says, or a refusal naming what is missing.

    Exactly one of ``when`` and ``repeat`` is the moment; both or neither is refused rather than
    resolved by preference.
    """
    from reminders import store as store_mod

    if not str(text or "").strip():
        raise SpecRefused("محتاج نص التذكير.", ("text",))
    has_when, has_repeat = bool(str(when or "").strip()), repeat is not None
    if has_when and has_repeat:
        raise SpecRefused("اختار واحد: وقت مرة واحدة ('when') أو تكرار ('repeat')، مش الاتنين.")
    if not has_when and not has_repeat:
        raise SpecRefused("محتاج وقت: 'when' أو 'repeat'.", ("when", "repeat"))

    record: dict[str, Any] = {
        "id": reminder_id or store_mod.new_id(), "kind": "timer", "text": text.strip(),
        "language": language, "timezone": zone, "status": store_mod.PENDING,
        "created_at": now.isoformat(), "attempts": 0, "route": dict(route or {}),
        "identity": identity, "repeat": None,
    }
    if has_when:
        due = parse_when(when, zone_for(zone), now)
        if due.at <= now - timedelta(seconds=60):
            raise SpecRefused("الوقت ده عدّى. ابعت وقت جاي.")
        record.update({"due_at": due.utc_iso, "local_due": due.local_iso, "note": due.note})
        return record

    rule = normalize_rule(repeat, zone=zone, today=now.astimezone(zone_for(zone)).date())
    first = next_after(rule, now)
    record.update({"repeat": rule, "due_at": first.astimezone(UTC).isoformat(),
                   "local_due": first.isoformat(), "note": ""})
    return record


def advance(record: dict[str, Any], now: datetime) -> bool:
    """Move a recurring record to its next occurrence after ``now``; False when it has no rule."""
    rule = record.get("repeat")
    if not isinstance(rule, dict):
        return False
    from reminders import store as store_mod

    upcoming = next_after(rule, now)
    previous_due, fired_at = record.get("local_due"), record.get("fired_at")
    record["due_at"] = upcoming.astimezone(UTC).isoformat()
    record["local_due"] = upcoming.isoformat()
    record["status"] = store_mod.PENDING
    record["attempts"] = 0
    record.pop("fired_at", None)
    history = record.get("history") if isinstance(record.get("history"), list) else []
    record["history"] = (history + [{"due_at": previous_due, "fired_at": fired_at}])[-10:]
    return True
