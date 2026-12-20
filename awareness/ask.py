"""The one piece only he can supply, asked for in his own words.

A question here is not a fallback for a failure. It is what the layer does when the message is
understood completely and one thing in it is his alone: an hour he has not named, a thing he has
not said. The question names what is already known and asks only for the rest, so it reads as
somebody who was listening - "every day at what time?", not "please specify a time".

Nothing in this module ever proposes a value. There is no default hour to fall back on, because the
whole point of asking is that the answer is his and not the layer's.
"""

from __future__ import annotations

from typing import Optional

from awareness.model import TIME, Intent, Moment

TEXTS = {
    "ar": {
        "time_every": "تمام، {thing} كل يوم الساعة كام؟",
        "time_every_bare": "تمام، كل يوم الساعة كام؟",
        "time_day": "{when} الساعة كام؟",
        "time": "الساعة كام؟",
        "thing": "أفكرك بإيه؟",
        "thing_every": "أفكرك بإيه كل يوم؟",
        "which_time": "في أكتر من وقت في رسالتك — أنهي واحد أستخدمه: {options}؟",
    },
    "en": {
        "time_every": "Done - {thing} every day at what time?",
        "time_every_bare": "Done - every day at what time?",
        "time_day": "{when} at what time?",
        "time": "At what time?",
        "thing": "Remind you about what?",
        "thing_every": "Remind you about what, every day?",
        "which_time": "There is more than one time in your message - which one should I use: {options}?",
    },
}

_MAX_THING = 60


def _thing(intent: Intent) -> str:
    """The thing the intent is about, named in one short line that fits inside a question."""
    value = " ".join(str(intent.about or "").split())
    if len(value) > _MAX_THING:
        return value[:_MAX_THING].rstrip() + "…"
    return value


def _recurring(intent: Intent) -> bool:
    return "recurrence" in intent.slots


def time_question(intent: Intent, *, language: str = "ar", moment: Optional[Moment] = None) -> str:
    """Ask for the hour, naming the day or the repetition he already gave."""
    words = TEXTS.get(language, TEXTS["ar"])
    thing = _thing(intent)
    if _recurring(intent):
        return words["time_every"].format(thing=thing) if thing else words["time_every_bare"]
    if moment is not None and moment.phrase:
        return words["time_day"].format(when=moment.phrase)
    return words["time"]


def thing_question(intent: Intent, *, language: str = "ar") -> str:
    words = TEXTS.get(language, TEXTS["ar"])
    return words["thing_every"] if _recurring(intent) else words["thing"]


def which_time(options: tuple[str, ...], *, language: str = "ar") -> str:
    words = TEXTS.get(language, TEXTS["ar"])
    return words["which_time"].format(options=" / ".join(options))


def for_missing(intent: Intent, missing: str, *, language: str = "ar",
                moment: Optional[Moment] = None) -> str:
    """The question for the meaning the intent is still short of."""
    if missing == TIME:
        return time_question(intent, language=language, moment=moment)
    return thing_question(intent, language=language)
