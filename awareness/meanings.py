"""What one sentence carries: a moment, a repetition, a thing pointed at, a negation, an ordinal.

This is the part that has to work in the language he actually writes in, which is Egyptian Arabic
half the time and English the rest, often in one message. It reads both with the same rules and
without a model: a time is a time in either script, "بكرة" and "tomorrow" resolve the same way, and
a repetition is a repetition whatever word carries it.

What it deliberately does *not* do is decide what he wants. There is no vocabulary of features
here: nothing matches "remind" to a reminder. The output is what the sentence carried, plus
:attr:`Extraction.residue` - whatever he named that no meaning accounts for - so the layer can fill
a slot from his own words and can tell the difference between a message it has understood and one
it has not.

A moment that names a day but no hour is a moment, and it is marked incomplete on purpose: "بكرة"
and "tomorrow morning" are his to finish, and the one thing this layer must never do is turn them
into an hour nobody chose.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Optional

from awareness.model import (
    NEGATION,
    ORDINAL,
    RECURRENCE,
    REFERENCE,
    TIME,
    Extraction,
    Meaning,
    Moment,
)
from awareness.text import FRAME, ORDINALS, POINTING, bare, clauses, normalize, tokens

_ISO = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[t ]\d{2}:\d{2}(?::\d{2})?)?\b")
_DATE = re.compile(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b")
_DURATION = re.compile(
    r"\b(?:in|after|بعد)\s+\d+(?:\.\d+)?\s*"
    r"(?:s|sec|secs|second|seconds|m|min|mins|minute|minutes|h|hr|hrs|hour|hours|d|day|days|"
    r"ثانيه|ثواني|دقيقه|دقايق|ساعه|ساعات|يوم|ايام)\b")
_CLOCK = re.compile(
    r"(?:(?:at|around|الساعه)\s+)?\b\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)\b"
    r"|\b(?:at|الساعه)\s+\d{1,2}(?::\d{2})?\b"
    r"|\b\d{1,2}:\d{2}\b"
    r"|\b\d{1,2}(?::\d{2})?\s*(?:الصبح|صباحا|بعد الضهر|العصر|بالليل|الليل|الفجر|الظهر|"
    r"morning|evening|night|afternoon)\b")
# A whole message that is one number: the shape an answer to "at what time?" arrives in.
_WHOLE_HOUR = re.compile(r"^\s*(\d{1,2})(?::(\d{2}))?\s*$")
_DAY = re.compile(r"\b(today|tonight|tomorrow|tmrw|بكره|النهارده|الليله|غدا|بعد بكره)\b")
_WEEKDAY = re.compile(
    r"\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"الاتنين|الاثنين|الثلاثاء|التلات|الاربع|الخميس|الجمعه|السبت|الاحد)\b")
_DAYPART = re.compile(
    r"\b(morning|afternoon|evening|night|noon|midnight|"
    r"الصبح|صباحا|بعد الضهر|العصر|بالليل|الليل|المغرب|الفجر|الظهر)\b")
_RECURRENCE = re.compile(
    r"\b(every\s+(?:other\s+)?(?:day|morning|evening|week|month|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
    r"daily|weekly|monthly|"
    r"كل\s+(?:يوم|صباح|مساء|اسبوع|شهر|الاتنين|الثلاثاء|التلات|الاربع|الخميس|الجمعه|السبت|الاحد)|"
    r"يوميا|اسبوعيا|شهريا)\b")
_NEGATION = re.compile(r"\b(not|never|no|don'?t|doesn'?t|isn'?t|مش|لا|متحطش|بلاش|غير|الا)\b")

_WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
    "الاتنين": 0, "الاثنين": 0, "الثلاثاء": 1, "التلات": 1, "الاربع": 2,
    "الخميس": 3, "الجمعه": 4, "السبت": 5, "الاحد": 6,
}
_DAY_WORDS = {"tomorrow": "tomorrow", "tmrw": "tomorrow", "بكره": "tomorrow", "غدا": "tomorrow",
              "today": "today", "tonight": "today", "النهارده": "today", "الليله": "today",
              "بعد بكره": "tomorrow"}
_MERIDIEM = {"am": "am", "a.m.": "am", "pm": "pm", "p.m.": "pm"}
_DAYPARTS = {
    "morning": "morning", "الصبح": "morning", "صباحا": "morning",
    "afternoon": "afternoon", "بعد الضهر": "afternoon", "العصر": "afternoon", "noon": "afternoon",
    "evening": "evening", "night": "evening", "بالليل": "evening", "الليل": "evening",
    "المغرب": "evening", "midnight": "evening", "الظهر": "afternoon", "الفجر": "morning",
}
_UNIT = {"s": "s", "sec": "s", "secs": "s", "second": "s", "seconds": "s", "ثانيه": "s", "ثواني": "s",
         "m": "m", "min": "m", "mins": "m", "minute": "m", "minutes": "m", "دقيقه": "m", "دقايق": "m",
         "h": "h", "hr": "h", "hrs": "h", "hour": "h", "hours": "h", "ساعه": "h", "ساعات": "h",
         "d": "d", "day": "d", "days": "d", "يوم": "d", "ايام": "d"}


def _clock_phrase(hour: int, minute: int, meridiem: str, daypart: str) -> Optional[str]:
    """``HH:MM`` in 24 hours, from the hour he said and whatever told us which half of the day.

    A part of the day is used only to disambiguate a 12-hour clock, never to invent an hour: night
    hours below five are the small hours of the same night, which is what "بالليل ٢" means.
    """
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        return None
    if meridiem == "pm" and hour < 12:
        hour += 12
    elif meridiem == "am" and hour == 12:
        hour = 0
    elif not meridiem and daypart and 1 <= hour <= 12:
        if daypart == "evening" and 5 <= hour <= 11:
            hour += 12
        elif daypart == "afternoon" and 1 <= hour <= 6:
            hour += 12
    return f"{hour:02d}:{minute:02d}"


def _clock_from(match: re.Match) -> Optional[tuple[int, int, str]]:
    """The hour, minute and meridiem a clock match named, in whichever of its shapes it came."""
    text = match.group(0)
    found = re.search(r"(\d{1,2})(?::(\d{2}))?", text)
    if found is None:
        return None
    meridiem = "am" if re.search(r"\bam\b|a\.m\.", text) else "pm" if re.search(r"\bpm\b|p\.m\.", text) else ""
    return int(found.group(1)), int(found.group(2) or 0), meridiem


def _duration_phrase(text: str) -> Optional[str]:
    """``in 30m`` from whatever shape the duration came in, so the reminder parser can read it."""
    amount = re.search(r"\d+(?:\.\d+)?", text)
    unit = re.search(r"([a-z]+|[\u0621-\u064a]+)$", text.replace(" ", ""))
    if amount is None or unit is None:
        return None
    short = _UNIT.get(unit.group(0))
    return f"in {amount.group(0)}{short}" if short else None


def _next_weekday(day: date, weekday: int) -> date:
    """The next time that weekday comes round, today included."""
    return day + timedelta(days=(weekday - day.weekday()) % 7)


def _resolve(phrase: str, zone: str, now: datetime):
    """The instant a phrase names, through the reminder parser the rest of the product uses."""
    from reminders.parse import WhenError, parse_when, zone_for

    try:
        due = parse_when(phrase, zone_for(zone), now)
    except (WhenError, ValueError, TypeError):
        return None, ""
    return due, due.note


def _day_for(parts: dict[str, list[re.Match]], now: datetime) -> Optional[date]:
    """The day a clause named, if it named one: a weekday, "tomorrow", "today", or nothing."""
    if parts.get("weekday"):
        weekday = parts["weekday"][0].group(0)
        return _next_weekday(now.date(), _WEEKDAYS.get(weekday, now.weekday()))
    if parts.get("day"):
        word = _DAY_WORDS.get(parts["day"][0].group(0), "")
        if word == "tomorrow":
            return now.date() + timedelta(days=1)
        if word == "today":
            return now.date()
    return None


def _daypart_of(parts: dict[str, list[re.Match]]) -> str:
    if not parts.get("daypart"):
        return ""
    return _DAYPARTS.get(parts["daypart"][0].group(0), "")


def _clock_moment(clock: tuple[int, int, str], daypart: str, day: Optional[date],
                  zone: str, now: datetime) -> Optional[Moment]:
    """One hour he named, on the day he named it - complete, because an hour was said."""
    hour, minute, meridiem = clock
    spoken = _clock_phrase(hour, minute, meridiem, daypart)
    if spoken is None:
        return None
    if day is not None:
        spoken = f"{day.isoformat()}T{spoken}"
    due, note = _resolve(spoken, zone, now)
    if due is None:
        return Moment(phrase=spoken, day=day, daypart=daypart)
    return Moment(phrase=spoken, at=due.at, day=due.at.date(), complete=True, note=note)


def _single(parts: dict[str, list[re.Match]], zone: str, now: datetime) -> Optional[Moment]:
    """A clause's moment when it named no hour: a duration, an ISO stamp, a day, or a part of one."""
    phrase = " ".join(match.group(0) for kind in ("day", "weekday", "daypart", "clock", "date", "iso", "duration")
                      for match in parts.get(kind, []))
    if not phrase:
        return None
    if parts.get("duration"):
        spoken = _duration_phrase(parts["duration"][0].group(0))
        due, note = _resolve(spoken, zone, now) if spoken else (None, "")
        if due is None:
            return Moment(phrase=phrase)
        return Moment(phrase=phrase, at=due.at, day=due.at.date(), complete=True, note=note)
    if parts.get("iso"):
        due, note = _resolve(parts["iso"][0].group(0), zone, now)
        stamped = parts["iso"][0].group(0)
        complete = ("t" in stamped or " " in stamped) and due is not None
        return Moment(phrase=phrase, at=due.at if due else None, day=due.at.date() if due else None,
                      complete=complete, note=note)
    return Moment(phrase=phrase, day=_day_for(parts, now), daypart=_daypart_of(parts))


def _moments(parts: dict[str, list[re.Match]], zone: str, now: datetime) -> list[Moment]:
    """Every moment one clause named, in the order it named them: two times stay two times."""
    clocks = parts.get("clock") or []
    if not clocks or parts.get("duration") or parts.get("iso"):
        single = _single(parts, zone, now)
        return [single] if single is not None else []
    day, daypart = _day_for(parts, now), _daypart_of(parts)
    moments = []
    for match in clocks:
        clock = _clock_from(match)
        if clock is None:
            continue
        moment = _clock_moment(clock, daypart, day, zone, now)
        if moment is not None:
            moments.append(moment)
    return moments


def whole_moment(text: str, *, now: datetime, zone: str) -> Optional[Moment]:
    """The whole message read as one hour - what an answer to "at what time?" looks like.

    Only used where a question asked for a time, so a bare "7" is an hour and not a quantity; the
    day is the parser's usual one (today, or tomorrow when today's has gone).
    """
    match = _WHOLE_HOUR.match(normalize(text))
    if match is None:
        return None
    spoken = _clock_phrase(int(match.group(1)), int(match.group(2) or 0), "", "")
    if spoken is None:
        return None
    due, note = _resolve(spoken, zone, now)
    if due is None:
        return None
    return Moment(phrase=normalize(text), at=due.at, day=due.at.date(), complete=True, note=note)


def recurrence_kind(phrase: str) -> str:
    """What kind of repetition a phrase names, in the one vocabulary the cron builder takes."""
    text = normalize(phrase)
    for weekday, index in _WEEKDAYS.items():
        if weekday in text:
            return f"weekday:{index}"
    if "month" in text or "شهر" in text:
        return "monthly"
    if "week" in text or "اسبوع" in text:
        return "weekly"
    if "morning" in text or "evening" in text or "صباح" in text or "مساء" in text:
        return "daily"
    return "daily"


def cron(kind: str, moment: Optional[Moment]) -> str:
    """The five-field schedule for a repetition at a moment: the hour is his, so it is never filled."""
    if moment is None or not moment.complete or moment.at is None:
        return ""
    at = moment.at
    head = f"{at.minute} {at.hour}"
    if kind.startswith("weekday:"):
        return f"{head} * * {(int(kind.split(':')[1]) + 1) % 7}"
    if kind == "monthly":
        return f"{head} {at.day} * *"
    if kind == "weekly":
        return f"{head} * * {at.weekday()}"
    return f"{head} * * *"


def _time_parts(norm: str, begin: int, end: int) -> dict[str, list[re.Match]]:
    """Every time-ish match inside one clause, grouped by the part of a moment it names."""
    parts: dict[str, list[re.Match]] = {}
    window = norm[begin:end]
    for kind, pattern in (("iso", _ISO), ("date", _DATE), ("duration", _DURATION), ("clock", _CLOCK),
                          ("day", _DAY), ("weekday", _WEEKDAY), ("daypart", _DAYPART)):
        found = list(pattern.finditer(window))
        if found:
            parts[kind] = found
    return parts


def _pointing(norm: str) -> list[tuple[str, str, tuple[int, int]]]:
    """Every pointing phrase in the message, longest phrase first so "the same thing" wins."""
    found: list[tuple[str, str, tuple[int, int]]] = []
    taken: list[tuple[int, int]] = []
    phrases = sorted(((kind, phrase) for kind, words in POINTING.items() for phrase in words),
                     key=lambda pair: -len(pair[1]))
    for kind, phrase in phrases:
        for match in re.finditer(rf"(?<![\w\u0600-\u06ff]){re.escape(phrase)}(?![\w\u0600-\u06ff])", norm):
            span = (match.start(), match.end())
            if any(begin < span[1] and span[0] < end for begin, end in taken):
                continue
            taken.append(span)
            found.append((kind, phrase, span))
    return sorted(found, key=lambda row: row[2][0])


def _ordinal_number(phrase: str) -> int:
    words = tokens(phrase)
    for word in words:
        if word in ORDINALS:
            return ORDINALS[word]
    return -1


def read(text: str, *, now: datetime, zone: str = "UTC") -> Extraction:
    """Everything the message carried, and what is left of it that nothing accounted for."""
    norm = normalize(text)
    if not norm:
        return Extraction()
    meanings: list[Meaning] = []
    spans: list[tuple[int, int]] = []

    for begin, end in clauses(norm):
        parts = _time_parts(norm, begin, end)
        for moment in _moments(parts, zone, now):
            meanings.append(Meaning(kind=TIME, text=moment.phrase, span=(begin, end), moment=moment))
        if parts:
            spans.extend((match.start() + begin, match.end() + begin)
                         for matches in parts.values() for match in matches)
        for match in _RECURRENCE.finditer(norm[begin:end]):
            span = (match.start() + begin, match.end() + begin)
            meanings.append(Meaning(kind=RECURRENCE, text=match.group(0), span=span,
                                    detail=recurrence_kind(match.group(0))))
            spans.append(span)
        for match in _NEGATION.finditer(norm[begin:end]):
            span = (match.start() + begin, match.end() + begin)
            meanings.append(Meaning(kind=NEGATION, text=match.group(0), span=span))
            spans.append(span)

    for kind, phrase, span in _pointing(norm):
        if kind == "ordinal":
            meanings.append(Meaning(kind=ORDINAL, text=phrase, span=span, number=_ordinal_number(phrase)))
        else:
            meanings.append(Meaning(kind=REFERENCE, text=phrase, span=span, detail=kind))
        spans.append(span)

    meanings.sort(key=lambda meaning: meaning.span[0])
    return Extraction(meanings=tuple(meanings), residue=_residue(norm, spans), text=norm)


def _residue(norm: str, spans: list[tuple[int, int]]) -> str:
    """What he named that no meaning accounted for, with the asking words taken out."""
    left = list(norm)
    for begin, end in spans:
        for index in range(begin, min(end, len(left))):
            left[index] = " "
    return " ".join(word for word in tokens("".join(left)) if word not in FRAME and bare(word) not in FRAME)
