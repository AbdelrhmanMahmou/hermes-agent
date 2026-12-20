"""Prayer times computed locally for a city: no API, no key, no credit.

The calculation is the standard solar-position method (declination and equation of time, hour
angles for the twilight and shadow angles). The default method is the Egyptian General Authority
of Survey (Fajr 19.5°, Isha 17.5°), and both the method and the place are configurable so the tool
is not hard-wired to Cairo.
"""

import json
import logging
import math
from datetime import date, datetime, timedelta, timezone as _tz
from typing import Any, Dict, Optional

from zoneinfo import ZoneInfo

from tools.registry import registry

logger = logging.getLogger(__name__)

# Twilight angles and Asr shadow factor per convention.
METHODS: dict[str, dict[str, float]] = {
    "egyptian": {"fajr": 19.5, "isha": 17.5, "asr": 1.0, "maghrib_minutes": 0, "dhuhr_minutes": 1},
    "mwl": {"fajr": 18.0, "isha": 17.0, "asr": 1.0, "maghrib_minutes": 0, "dhuhr_minutes": 0},
    "isna": {"fajr": 15.0, "isha": 15.0, "asr": 1.0, "maghrib_minutes": 0, "dhuhr_minutes": 0},
    "umm_al_qura": {"fajr": 18.5, "isha": 0.0, "isha_minutes": 90, "asr": 1.0, "maghrib_minutes": 0, "dhuhr_minutes": 0},
    "karachi": {"fajr": 18.0, "isha": 18.0, "asr": 1.0, "maghrib_minutes": 0, "dhuhr_minutes": 0},
}

# A few places by name, so a guest can ask for their own city without coordinates.
PLACES: dict[str, dict[str, Any]] = {
    "cairo": {"lat": 30.0444, "lon": 31.2357, "tz": "Africa/Cairo", "method": "egyptian"},
    "alexandria": {"lat": 31.2001, "lon": 29.9187, "tz": "Africa/Cairo", "method": "egyptian"},
    "giza": {"lat": 30.0131, "lon": 31.2089, "tz": "Africa/Cairo", "method": "egyptian"},
    "riyadh": {"lat": 24.7136, "lon": 46.6753, "tz": "Asia/Riyadh", "method": "umm_al_qura"},
    "jeddah": {"lat": 21.4858, "lon": 39.1925, "tz": "Asia/Riyadh", "method": "umm_al_qura"},
    "dubai": {"lat": 25.2048, "lon": 55.2708, "tz": "Asia/Dubai", "method": "mwl"},
    "london": {"lat": 51.5074, "lon": -0.1278, "tz": "Europe/London", "method": "mwl"},
    "istanbul": {"lat": 41.0082, "lon": 28.9784, "tz": "Europe/Istanbul", "method": "mwl"},
}
PRAYERS = ("fajr", "sunrise", "dhuhr", "asr", "maghrib", "isha")


def _fix_angle(angle: float) -> float:
    angle = angle - 360.0 * math.floor(angle / 360.0)
    return angle + 360.0 if angle < 0 else angle


def _fix_hour(hour: float) -> float:
    hour = hour - 24.0 * math.floor(hour / 24.0)
    return hour + 24.0 if hour < 0 else hour


def _julian(year: int, month: int, day: int) -> float:
    if month <= 2:
        year, month = year - 1, month + 12
    a = math.floor(year / 100)
    b = 2 - a + math.floor(a / 4)
    return (math.floor(365.25 * (year + 4716)) + math.floor(30.6001 * (month + 1))
            + day + b - 1524.5)


def _sun_position(jd: float) -> tuple[float, float]:
    """Solar declination (degrees) and equation of time (hours) for a Julian day."""
    d = jd - 2451545.0
    g = _fix_angle(357.529 + 0.98560028 * d)
    q = _fix_angle(280.459 + 0.98564736 * d)
    big_l = _fix_angle(q + 1.915 * math.sin(math.radians(g)) + 0.020 * math.sin(math.radians(2 * g)))
    e = 23.439 - 0.00000036 * d
    ra = math.degrees(math.atan2(math.cos(math.radians(e)) * math.sin(math.radians(big_l)),
                                 math.cos(math.radians(big_l)))) / 15.0
    decl = math.degrees(math.asin(math.sin(math.radians(e)) * math.sin(math.radians(big_l))))
    return decl, _fix_hour(q / 15.0 - _fix_hour(ra))


def _hour_angle(angle: float, decl: float, lat: float) -> Optional[float]:
    """Hours from noon at which the sun sits at ``angle`` degrees of altitude."""
    numerator = -math.sin(math.radians(angle)) - math.sin(math.radians(decl)) * math.sin(math.radians(lat))
    denominator = math.cos(math.radians(decl)) * math.cos(math.radians(lat))
    ratio = numerator / denominator
    if ratio > 1 or ratio < -1:  # the sun never reaches that altitude here, today
        return None
    return math.degrees(math.acos(ratio)) / 15.0


def _asr_angle(factor: float, decl: float, lat: float) -> float:
    """The sun's altitude when an object's shadow is ``factor`` times its length."""
    return -math.degrees(math.atan(1.0 / (factor + math.tan(math.radians(abs(lat - decl))))))


def _tz_offset_hours(when: date, tz_name: str) -> float:
    try:
        offset = datetime(when.year, when.month, when.day, 12, tzinfo=ZoneInfo(tz_name)).utcoffset()
    except Exception:  # an unknown zone name: UTC is stated, never silently assumed
        logger.warning("prayer times: unknown timezone %r, using UTC", tz_name, exc_info=True)
        return 0.0
    return offset.total_seconds() / 3600.0 if offset else 0.0


def compute(day: date, *, lat: float, lon: float, tz_name: str = "Africa/Cairo",
            method: str = "egyptian") -> dict[str, Any]:
    """The five prayers (plus sunrise) for one day and place, as local ``HH:MM`` strings."""
    settings = METHODS.get(method, METHODS["egyptian"])
    jd = _julian(day.year, day.month, day.day)
    decl, eqt = _sun_position(jd)
    tz_hours = _tz_offset_hours(day, tz_name)
    noon = _fix_hour(12.0 - eqt) + tz_hours - lon / 15.0

    def clock(hours: Optional[float], *, up: bool = False) -> Optional[str]:
        """Local HH:MM; ``up`` rounds to the next minute, the way sunset tables are published."""
        if hours is None:
            return None
        minutes = _fix_hour(hours) * 60
        total = math.ceil(minutes - 1e-9) if up else round(minutes)
        return f"{total // 60:02d}:{total % 60:02d}"

    rise_set = _hour_angle(0.833, decl, lat)
    fajr_ha = _hour_angle(settings["fajr"], decl, lat)
    isha_ha = _hour_angle(settings["isha"], decl, lat) if settings.get("isha") else None
    asr_ha = _hour_angle(_asr_angle(settings["asr"], decl, lat), decl, lat)
    maghrib = (noon + rise_set + settings["maghrib_minutes"] / 60.0) if rise_set is not None else None

    times = {
        "fajr": clock(noon - fajr_ha) if fajr_ha is not None else None,
        "sunrise": clock(noon - rise_set) if rise_set is not None else None,
        "dhuhr": clock(noon + settings.get("dhuhr_minutes", 0) / 60.0),
        "asr": clock(noon + asr_ha) if asr_ha is not None else None,
        "maghrib": clock(maghrib, up=True),
        "isha": (clock(noon + isha_ha) if isha_ha is not None
                 else (clock(maghrib + settings["isha_minutes"] / 60.0)
                       if settings.get("isha_minutes") and maghrib is not None else None)),
    }
    return {"date": day.isoformat(), "lat": lat, "lon": lon, "timezone": tz_name,
            "method": method, "times": times}


def _resolve(place: Optional[str], lat: Optional[float], lon: Optional[float],
             tz_name: Optional[str], method: Optional[str]) -> dict[str, Any]:
    preset = PLACES.get((place or "").strip().lower())
    if preset:
        return {"lat": preset["lat"], "lon": preset["lon"], "tz": preset["tz"],
                "method": preset["method"], "place": (place or "").lower()}
    if lat is None or lon is None:
        raise ValueError("قولي البلد أو ابعتهالي بالإحداثيات: latitude و longitude.")
    return {"lat": lat, "lon": lon, "tz": tz_name or "Africa/Cairo",
            "method": method or "egyptian", "place": place or "coordinates"}


def prayer_times_tool(place: str = "", when: str = "", latitude: Optional[float] = None,
                      longitude: Optional[float] = None, timezone: str = "",
                      method: str = "") -> str:
    """Prayer times for a place and day, computed locally."""
    try:
        spot = _resolve(place, latitude, longitude, timezone, method)
        if method:
            spot["method"] = method
        day = date.fromisoformat(when) if when else date.today()
    except ValueError as err:
        return json.dumps({"success": False, "error": str(err)}, ensure_ascii=False)
    result = compute(day, lat=spot["lat"], lon=spot["lon"], tz_name=spot["tz"], method=spot["method"])
    result["place"] = spot["place"]
    result["success"] = True
    missing = [name for name in ("fajr", "dhuhr", "asr", "maghrib", "isha") if not result["times"][name]]
    if missing:
        result["note"] = "المواقيت دي مش بتحصل في المكان ده النهاردة: " + ", ".join(missing)
    return json.dumps(result, ensure_ascii=False)


def next_prayer(now: datetime, *, lat: float, lon: float, tz_name: str,
                method: str = "egyptian") -> Optional[dict[str, str]]:
    """The next prayer after ``now`` (local aware datetime) and its time."""
    for offset in (0, 1):
        day = (now + timedelta(days=offset)).date()
        table = compute(day, lat=lat, lon=lon, tz_name=tz_name, method=method)["times"]
        for name in ("fajr", "dhuhr", "asr", "maghrib", "isha"):
            stamp = table.get(name)
            if not stamp:
                continue
            hour, minute = (int(part) for part in stamp.split(":"))
            moment = now.replace(hour=hour, minute=minute, second=0, microsecond=0) + timedelta(days=offset)
            if moment > now:
                return {"prayer": name, "at": moment.isoformat(), "time": stamp}
    return None


# The registry reads ``schema["parameters"]`` (OpenAI function shape): a bare JSON Schema here shipped
# the tool to the model with no parameters at all, so a call could only ever be made empty.
PRAYER_TIMES_SCHEMA = {
    "parameters": {
        "type": "object",
        "properties": {
            "place": {"type": "string", "description": "City name, e.g. cairo, alexandria, riyadh."},
            "when": {"type": "string", "description": "Day as YYYY-MM-DD; today when empty."},
            "latitude": {"type": "number", "description": "Latitude, when the place is not in the table."},
            "longitude": {"type": "number", "description": "Longitude, when the place is not in the table."},
            "timezone": {"type": "string", "description": "IANA timezone, e.g. Africa/Cairo."},
            "method": {"type": "string", "description": "egyptian, mwl, isna, umm_al_qura, karachi."},
        },
    },
}

registry.register(
    name="prayer_times",
    toolset="prayer",
    schema=PRAYER_TIMES_SCHEMA,
    handler=lambda args, **kw: prayer_times_tool(
        place=args.get("place", "") or "", when=args.get("when", "") or "",
        latitude=args.get("latitude"), longitude=args.get("longitude"),
        timezone=args.get("timezone", "") or "", method=args.get("method", "") or ""),
    description="Prayer times for a city and day, computed locally with no API.",
)
