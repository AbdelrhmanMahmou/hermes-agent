"""One message, read: what it points at, what it wants, and what is still his to supply.

The reader puts the three parts together and nothing else. The message's meanings come from
``meanings``, the thing it is about comes from ``referent`` (or from the question the layer asked
last, when this message is the answer), and the capability that fits comes from ``capabilities`` -
never from a word in the message.

What it takes on is deliberately narrow, and the narrowness is the point. The layer reaches for a
capability only when the message is *scheduled*: it carries a moment or a repetition, and it points
at something already on the table. That is the shape that used to go wrong - the hour nobody named,
the thing across a gap - and it is the shape where a missing piece is his alone. Everything else it
reads and hands over:

* it knows what he means and has everything it needs - the reading is complete, and the turn gets
  the exact call instead of a summary to interpret;
* it knows what he means and one piece is his alone - an hour he did not name - and it asks, once,
  instead of choosing for him;
* it knows what he means but not what he wants done with it - he pointed at something and said
  something the layer has no capability for - and it carries the referent to the turn, which is
  what the turn was missing.

Anything else is silent. That is the common case and it is deliberately the cheapest one: a fresh
request is the turn's work, and a layer that read every message as an instruction would be the
keyword matcher this replaces.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Callable, Optional

from awareness import ask, capabilities, focus as focus_mod, judge, meanings, referent
from awareness.model import (
    ACT,
    ASK,
    CARRY,
    RECURRENCE,
    SILENT,
    TIME,
    Conversation,
    Intent,
    Moment,
    Question,
    Reading,
    Turn,
)

# How much better the best capability has to fit before the rule settles it alone.
MARGIN = 0.15

_WHICH_MOMENT = ("Which moment is when the request itself should happen, not a time inside "
                 "something he is talking about?")


def _language(text: str, explicit: Optional[str]) -> str:
    if str(explicit or "").lower().startswith("en"):
        return "en"
    if str(explicit or "").lower().startswith("ar"):
        return "ar"
    return "ar" if any("\u0600" <= char <= "\u06ff" for char in text) else "en"


def _moment(extraction, *, text: str, conversation: Optional[Conversation],
            judge_fn: Optional[Callable]) -> tuple[Optional[Moment], bool]:
    """The moment the request itself is about, and whether a judgement was needed to find it."""
    moments = extraction.moments
    if not moments:
        return None, False
    if len(moments) == 1:
        return moments[0], False
    complete = [moment for moment in moments if moment.complete]
    if len(complete) == 1:
        return complete[0], False
    pick = judge.choose(_WHICH_MOMENT, tuple(moment.describe() for moment in moments),
                        message=text, conversation=conversation, call=judge_fn)
    return (moments[pick] if pick is not None else None), True


def _chosen(extraction, *, text: str, conversation, judge_fn) -> tuple[Optional[capabilities.Capability], bool]:
    """The capability this message is about, settled by rule unless two fit equally well."""
    ranked = capabilities.candidates(extraction)
    if not ranked:
        return None, False
    if len(ranked) == 1:
        return ranked[0], False
    kinds = extraction.kinds()
    if capabilities.coverage(ranked[0], kinds) - capabilities.coverage(ranked[1], kinds) > MARGIN:
        return ranked[0], False
    pick = judge.choose("Which of these is he asking for?", tuple(cap.description for cap in ranked),
                        message=text, conversation=conversation, call=judge_fn)
    return (ranked[pick] if pick is not None else None), True


def _fill(capability, extraction, references, *, text, conversation, judge_fn, zone, language,
          route) -> tuple[Intent, bool, Optional[Moment]]:
    """Everything the capability needs, from what he said and from what is already recorded."""
    slots: dict = {}
    missing: list[str] = []
    filled: list[tuple[str, str]] = []
    params = dict(capability.params)
    thing = referent.carried(references)
    moment, judged = _moment(extraction, text=text, conversation=conversation, judge_fn=judge_fn)

    about = ""
    if "thing" in capability.requires:
        if thing is not None:
            slots[params["thing"]] = focus_mod.payload(thing)
            about = thing.label
            filled.append(("thing", f"the {thing.kind} he pointed at, {_back(references, thing)}"))
        else:
            missing.append("thing")
    if TIME in capability.requires:
        if moment is not None and moment.complete and moment.at is not None:
            filled.append((TIME, f'"{moment.phrase}"'))
        else:
            missing.append(TIME)
    if RECURRENCE in capability.requires:
        recurrence = extraction.recurrence
        if recurrence is not None:
            slots["recurrence"] = recurrence.detail
            filled.append((RECURRENCE, f'"{recurrence.text}"'))
        else:
            missing.append(RECURRENCE)
    if not missing:
        when = params["time"]
        slots[when] = (meanings.cron(str(slots["recurrence"]), moment) if "recurrence" in slots
                       else moment.at.isoformat())
    # Recorded facts are filled, never asked for: his zone, his language, the chat this came from.
    slots["timezone"] = zone
    slots["language"] = language
    if "prompt" in slots and route.get("chat_id"):
        slots["deliver"] = f"{route.get('platform', '')}:{route['chat_id']}"
    filled.extend([("timezone", "recorded"), ("language", "recorded")])
    return Intent(capability=capability.name, action=capability.action, slots=slots, about=about,
                  missing=tuple(missing), filled=tuple(filled)), judged, moment


def _back(references, item) -> str:
    for reference in references:
        if reference.resolved is not None and reference.resolved.value == item.value:
            return f"{reference.turns_back} turns back" if reference.turns_back else "this turn"
    return "on the table"


def _answered(pending, extraction, references, *, now: datetime, zone: str,
              conversation, judge_fn) -> Optional[Reading]:
    """The intent the layer asked about, completed by the message that answers it - or nothing."""
    if pending is None or not pending.fresh(now) or not pending.missing:
        return None
    intent = pending.intent
    capability = capabilities.get(intent.capability)
    if capability is None:
        return None
    params = dict(capability.params)
    slots, filled, missing = dict(intent.slots), list(intent.filled), list(intent.missing)
    moment: Optional[Moment] = None
    judged = False
    if pending.missing == TIME:
        if extraction.residue:
            return None  # he said more than the answer: this is a new message, not a reply
        moment, judged = _moment(extraction, text=extraction.text, conversation=conversation, judge_fn=judge_fn)
        if moment is None or not moment.complete:
            moment = meanings.whole_moment(extraction.text, now=now, zone=zone)
        if moment is None or not moment.complete or moment.at is None:
            return None
        slots[params["time"]] = (meanings.cron(str(slots["recurrence"]), moment) if "recurrence" in slots
                                 else moment.at.isoformat())
        filled.append((TIME, f'"{moment.phrase}"'))
    elif pending.missing == "thing":
        thing = referent.carried(references)
        if thing is None and not extraction.residue:
            return None
        slots[params["thing"]] = focus_mod.payload(thing) if thing is not None else extraction.residue
        filled.append(("thing", "the thing he pointed at" if thing is not None else "his own words"))
    else:
        return None
    about = intent.about or (thing.label if pending.missing == "thing" and thing is not None else "")
    done = Intent(capability=intent.capability, action=intent.action, slots=slots, about=about,
                  missing=tuple(meaning for meaning in missing if meaning != pending.missing),
                  filled=tuple(filled))
    if done.missing:
        return None
    return Reading(kind=ACT, references=references, meanings=extraction.meanings, intent=done, judged=judged)


def read(
    text: str,
    *,
    conversation: Optional[Conversation] = None,
    now: Optional[datetime] = None,
    zone: str = "UTC",
    language: Optional[str] = None,
    pending=None,
    judge_fn: Optional[Callable] = None,
    route: Optional[dict] = None,
) -> Reading:
    """Read one message against the conversation it arrived in."""
    moment_now = now or datetime.now(UTC)
    conversation = conversation or Conversation()
    spoken = str(text or "").strip()
    if not spoken:
        return Reading(kind=SILENT)
    extraction = meanings.read(spoken, now=moment_now, zone=zone)
    # The message is the newest turn: "two turns back" has to count from it, not from the reply
    # before it, or everything he points at looks like it was said just now.
    context = conversation.with_turn(Turn(role="user", text=spoken))
    on_table = focus_mod.build(context)
    references = referent.resolve(extraction, on_table, conversation=context)
    language = _language(spoken, language)

    answered = _answered(pending, extraction, references, now=moment_now, zone=zone,
                         conversation=conversation, judge_fn=judge_fn)
    if answered is not None:
        return answered

    if not any(reference.resolved is not None for reference in references):
        return Reading(kind=SILENT, meanings=extraction.meanings)

    capability, judged = _chosen(extraction, text=spoken, conversation=conversation, judge_fn=judge_fn)
    if capability is None:
        return Reading(kind=CARRY, references=references, meanings=extraction.meanings, judged=judged)
    intent, judged_fill, moment = _fill(capability, extraction, references, text=spoken,
                                        conversation=conversation, judge_fn=judge_fn, zone=zone,
                                        language=language, route=route or {})
    judged = judged or judged_fill
    if intent.missing:
        if extraction.residue:
            return Reading(kind=CARRY, references=references, meanings=extraction.meanings,
                           intent=intent, judged=judged)
        question = Question(text=ask.for_missing(intent, intent.missing[0], language=language, moment=moment),
                            missing=intent.missing[0], intent=intent, language=language)
        return Reading(kind=ASK, references=references, meanings=extraction.meanings, intent=intent,
                       question=question, judged=judged)
    # Everything he said has to be accounted for before the layer acts on its own: a word it did not
    # understand is an instruction it must not answer over. The resolved call still rides the note,
    # so the turn gets it without having to work it out again.
    return Reading(kind=ACT if not extraction.residue else CARRY, references=references,
                   meanings=extraction.meanings, intent=intent, judged=judged)
