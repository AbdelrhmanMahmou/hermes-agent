"""Prayer-time reminders: a nudge before the adhan, a question after it.

The times are ``tools/prayer_times_tool.py``'s own calculation (verified against aladhan for
Cairo); this module only decides when to speak, what to say, and which prayer comes next. A plan
carries the speaker's city, method and zone, so nothing here is Cairo unless the speaker chose it.

A plan stores two one-shot reminders at a time - the nudge and the follow-up for the next prayer.
When one fires, ``ensure_next`` arms the pair for the prayer after it, so the sequence keeps going
across restarts without a recurring job whose fixed time would drift off the adhan.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any, Optional

from reminders import store as store_mod
from reminders.parse import resolve_wall, zone_for

PRAYERS = ("fajr", "dhuhr", "asr", "maghrib", "isha")
ARABIC_NAMES = {"fajr": "الفجر", "dhuhr": "الظهر", "asr": "العصر", "maghrib": "المغرب", "isha": "العشاء"}
ENGLISH_NAMES = {"fajr": "Fajr", "dhuhr": "Dhuhr", "asr": "Asr", "maghrib": "Maghrib", "isha": "Isha"}

DEFAULT_LEAD_MINUTES = 20
DEFAULT_FOLLOW_UP_MINUTES = 30
# A prayer whose adhan is this far behind is skipped rather than replayed hours later.
STALE_AFTER_MINUTES = 120
PHASES = ("nudge", "followup")


def _preset(city: str) -> Optional[dict[str, Any]]:
    from tools.prayer_times_tool import PLACES
    return PLACES.get((city or "").strip().lower())


def plan_from(*, city: str, method: str = "", timezone: str = "", lead_minutes: Optional[int] = None,
              follow_up_minutes: Optional[int] = None, language: str = "ar",
              latitude: Optional[float] = None, longitude: Optional[float] = None,
              route: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """A prayer plan for one speaker: their city, method, zone and how far ahead to speak."""
    preset = _preset(city)
    if preset is None and (latitude is None or longitude is None):
        from tools.prayer_times_tool import PLACES
        known = ", ".join(sorted(PLACES))
        raise ValueError(f"مش عارف المدينة '{city}'. ابعت الإحداثيات (latitude/longitude) أو واحدة من: {known}.")
    zone_name = timezone or (preset or {}).get("tz") or ""
    zone = zone_for(zone_name)
    lead = DEFAULT_LEAD_MINUTES if lead_minutes is None else int(lead_minutes)
    follow = DEFAULT_FOLLOW_UP_MINUTES if follow_up_minutes is None else int(follow_up_minutes)
    if lead < 0 or follow < 0:
        raise ValueError("lead_minutes و follow_up_minutes لازم يكونوا صفر أو أكبر.")
    return {
        "enabled": True,
        "city": (city or "").strip().lower() or "coordinates",
        "latitude": float(latitude if latitude is not None else preset["lat"]),
        "longitude": float(longitude if longitude is not None else preset["lon"]),
        "timezone": zone.key,
        "method": (method or (preset or {}).get("method") or "egyptian"),
        "lead_minutes": lead,
        "follow_up_minutes": follow,
        "language": "en" if str(language).lower().startswith("en") else "ar",
        "route": dict(route or {}),
    }


def enabled(data: dict[str, Any]) -> bool:
    plan = data.get("prayer") or {}
    return bool(plan.get("enabled"))


def times_for(plan: dict[str, Any], day: date) -> dict[str, Optional[str]]:
    """Local ``HH:MM`` per prayer for one day, from the shared astronomical calculation."""
    from tools.prayer_times_tool import compute
    table = compute(day, lat=plan["latitude"], lon=plan["longitude"],
                    tz_name=plan["timezone"], method=plan.get("method") or "egyptian")
    return table["times"]


def slot(plan: dict[str, Any], day: date, prayer: str) -> Optional[datetime]:
    """The adhan moment for one prayer on one day, as an aware local datetime."""
    stamp = times_for(plan, day).get(prayer)
    if not stamp:
        return None
    hour, minute = (int(part) for part in stamp.split(":"))
    moment, _note = resolve_wall(day, hour, minute, zone_for(plan["timezone"]))
    return moment


def next_slot(plan: dict[str, Any], after: datetime) -> Optional[dict[str, Any]]:
    """The first prayer after ``after`` (today, then the next two days for polar-ish gaps)."""
    zone = zone_for(plan["timezone"])
    local = after.astimezone(zone)
    for offset in range(3):
        day = local.date() + timedelta(days=offset)
        for prayer in PRAYERS:
            moment = slot(plan, day, prayer)
            if moment is not None and moment > local:
                return {"prayer": prayer, "day": day.isoformat(), "adhan": moment}
    return None


def texts(plan: dict[str, Any], prayer: str, adhan: datetime) -> dict[str, str]:
    """What the nudge and the follow-up say, in the plan's language."""
    clock = f"{adhan:%H:%M}"
    if plan.get("language") == "en":
        name = ENGLISH_NAMES[prayer]
        return {
            "nudge": f"{name} is at {clock}, in {plan['lead_minutes']} minutes.",
            "followup": (f"{name} was called at {clock}. Did you pray? Tell me and I'll record it."),
        }
    name = ARABIC_NAMES[prayer]
    return {
        "nudge": f"قرب أذان {name} الساعة {clock}.",
        "followup": f"أذّن {name} من شوية ({clock}). صليت؟ قولي «صليت {name}» وأنا أسجلها.",
    }


def _record(plan: dict[str, Any], prayer: str, day: str, phase: str, at: datetime,
            now: datetime, identity: Optional[dict[str, Any]]) -> dict[str, Any]:
    adhan = slot(plan, date.fromisoformat(day), prayer)
    spoken = texts(plan, prayer, adhan) if adhan is not None else {}
    return {
        "id": store_mod.new_id(),
        "key": f"prayer:{day}:{prayer}:{phase}",
        "kind": "prayer",
        "phase": phase,
        "day": day,
        "prayer": prayer,
        "adhan": adhan.isoformat() if adhan is not None else None,
        "text": spoken.get(phase, prayer),
        "language": plan.get("language") or "ar",
        "due_at": at.astimezone(UTC).isoformat(),
        "local_due": at.isoformat(),
        "timezone": plan.get("timezone"),
        "status": store_mod.PENDING,
        "created_at": now.isoformat(),
        "attempts": 0,
        "route": dict(plan.get("route") or {}),
        "identity": identity,
    }


def ensure_next(data: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
    """Arm the nudge and follow-up for the next prayer; returns the records it added.

    Idempotent: a pair already armed for that prayer is left alone, so a restart mid-cycle never
    doubles a message. A prayer that came due while the bot was off is still armed if it is recent
    enough to be useful, and the engine delivers it marked late; an older one is skipped.
    """
    plan = data.get("prayer") or {}
    if not plan.get("enabled"):
        return []
    upcoming = next_slot(plan, now)
    if upcoming is None:
        return []
    day, prayer, adhan = upcoming["day"], upcoming["prayer"], upcoming["adhan"]
    armed = {record.get("key") for record in data.get("reminders") or []}
    added: list[dict[str, Any]] = []
    for phase in PHASES:
        key = f"prayer:{day}:{prayer}:{phase}"
        if key in armed:
            continue
        if phase == "nudge":
            at = adhan - timedelta(minutes=plan["lead_minutes"])
        else:
            at = adhan + timedelta(minutes=plan["follow_up_minutes"])
        if phase == "nudge" and at <= now:
            continue  # a nudge after the adhan is noise; the follow-up still asks
        if now - at > timedelta(minutes=STALE_AFTER_MINUTES):
            continue
        record = _record(plan, prayer, day, phase, at, now, data.get("identity"))
        data.setdefault("reminders", []).append(record)
        added.append(record)
    return added
