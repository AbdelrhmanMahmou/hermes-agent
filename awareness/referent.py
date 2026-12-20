"""Which thing he means, when he does not say it again.

"It", "that", "the same", "the one before it", and their Egyptian equivalents are not vagueness to
be smoothed over; they are precise, and they are precise about something already on the table. This
module turns each of them into a :class:`Reference` with the thing it landed on and how many turns
back that was, so the turn can be told instead of guessing.

Two rules make the hard case work. A negation in the same clause rejects what it names - "not
yesterday's, the one before it" is a rejection followed by a step back, not a request for
yesterday's - and a clause that names a delivered thing in his own words (with no pointing word at
all) is still a reference, which is how a rejection can be about a thing rather than a pronoun.
"""

from __future__ import annotations

from typing import Optional

from awareness import focus as focus_mod
from awareness.model import (
    NEGATION,
    ORDINAL,
    REFERENCE,
    Conversation,
    Extraction,
    Focus,
    FocusItem,
    Meaning,
    Reference,
)
from awareness.text import clauses

# How a pointing phrase picks its target. The order of the table is the whole rule set.
BY_KIND = {
    "thing": "the newest thing on the table",
    "same": "the newest thing on the table, whole",
    "again": "the newest thing on the table, whole",
    "previous": "one step back from what was just rejected, or from the newest line",
    "ordinal": "that line of the newest message",
}


def _turns_back(conversation: Optional[Conversation], item: FocusItem) -> int:
    return conversation.turns_back(item.turn) if conversation is not None else 0


MIN_SUBSTANTIVE = 60


def _substantive(focus: Focus, item: FocusItem) -> bool:
    """Whether a message actually put something in front of him, rather than just answering.

    "the same thing" after a "you're welcome" means the list, not the pleasantry: a pointing word
    skips the messages that carried nothing, which is what lets it survive a few turns of small
    talk in between.
    """
    if item.kind != "message":
        return True
    return len(item.value) >= MIN_SUBSTANTIVE or bool(focus_mod.items_of(focus, item))


def _newest(focus: Focus) -> Optional[FocusItem]:
    for item in focus.items:
        if item.kind == "message" and _substantive(focus, item):
            return item
    return None


def _by_ordinal(focus: Focus, number: int) -> Optional[FocusItem]:
    message = focus_mod.newest_message(focus)
    if message is None:
        return None
    siblings = focus_mod.items_of(focus, message)
    if not siblings:
        return message
    if number < 0:
        return siblings[-1]
    return siblings[number] if number < len(siblings) else None


def _by_previous(focus: Focus, anchor: Optional[FocusItem]) -> Optional[FocusItem]:
    if anchor is not None:
        return focus_mod.before(focus, anchor) or focus_mod.previous_message(focus, anchor)
    message = focus_mod.newest_message(focus)
    if message is None:
        return None
    siblings = focus_mod.items_of(focus, message)
    return siblings[-2] if len(siblings) > 1 else focus_mod.previous_message(focus, message)


def _target(focus: Focus, meaning: Meaning, anchor: Optional[FocusItem]) -> Optional[FocusItem]:
    if meaning.kind == ORDINAL:
        return _by_ordinal(focus, meaning.number)
    kind = meaning.detail
    if kind == "previous":
        return _by_previous(focus, anchor)
    return _newest(focus)


def resolve(
    extraction: Extraction,
    focus: Focus,
    *,
    conversation: Optional[Conversation] = None,
) -> tuple[Reference, ...]:
    """Every reference in the message, in the order it appears, with what it landed on."""
    if not focus.items or not extraction.text:
        return ()
    pointing = sorted((*extraction.of(REFERENCE), *extraction.of(ORDINAL)), key=lambda m: m.span[0])
    negations = [meaning.span for meaning in extraction.of(NEGATION)]
    if not pointing and not negations:
        return ()
    references: list[Reference] = []
    anchor: Optional[FocusItem] = None
    for begin, end in clauses(extraction.text):
        inside = [meaning for meaning in pointing if begin <= meaning.span[0] < end]
        rejected = any(begin <= start < end for start, _ in negations)
        if inside:
            for meaning in inside:
                item = _target(focus, meaning, anchor)
                references.append(Reference(text=meaning.text, resolved=item,
                                            turns_back=_turns_back(conversation, item) if item else 0,
                                            how=BY_KIND.get(meaning.detail, ""), rejected=rejected,
                                            count=_count(focus, item)))
                if item is not None:
                    anchor = item
            continue
        if rejected:
            named = focus_mod.match(extraction.text[begin:end], focus)
            if named is not None:
                references.append(Reference(text=extraction.text[begin:end].strip(), resolved=named,
                                            turns_back=_turns_back(conversation, named),
                                            how="named and rejected", rejected=True, count=_count(focus, named)))
                anchor = named
    return tuple(references)


def _count(focus: Focus, item: Optional[FocusItem]) -> int:
    """How many lines the thing he pointed at was delivered with, for the note to say."""
    if item is None or item.kind != "message":
        return 0
    return len(focus_mod.items_of(focus, item))


def carried(references: tuple[Reference, ...]) -> Optional[FocusItem]:
    """The thing the message is about: the newest reference that was not a rejection."""
    for reference in reversed(references):
        if reference.resolved is not None and not reference.rejected:
            return reference.resolved
    return None


def rejected(references: tuple[Reference, ...]) -> tuple[Reference, ...]:
    return tuple(reference for reference in references if reference.rejected and reference.resolved is not None)
