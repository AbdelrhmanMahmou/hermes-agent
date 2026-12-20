"""What is already on the table, newest first.

A person's "it" reaches back to something already said, and what makes that possible is not a
memory of every word but a short list of the things that were actually put in front of him: the
messages the assistant delivered, the lines inside them, and the links. That list is what a
pointing word resolves against, and it is built from the conversation itself, so a reference four
turns back works exactly like one from the previous turn - it is the same list, only further down.

Only what was delivered counts. His own messages are already in the transcript for the turn to
read; the layer's job is the other side of the exchange, the thing he is now pointing at.
"""

from __future__ import annotations

import re
from typing import Optional

from awareness.model import Conversation, Focus, FocusItem
from awareness.text import FRAME, bare, tokens

_BULLET = re.compile(r"^\s*(?:[-*•–—]|\d+[.)])\s+(.*\S)\s*$")
_LINK = re.compile(r"https?://[^\s<>()\[\]]+")
_HEADING = re.compile(r"^\s*#{1,6}\s+(.*\S)\s*$")
_MAX_LABEL = 90


def _label(line: str) -> str:
    """One line, made readable as a label: markdown and decoration off, length bounded."""
    text = re.sub(r"[*_`]+", "", line).strip()
    text = re.sub(r"\s+", " ", text).rstrip(":：-–—,،. ")
    return text[:_MAX_LABEL].strip()


def _first_line(text: str) -> str:
    for line in (text or "").splitlines():
        if line.strip():
            heading = _HEADING.match(line)
            return _label(heading.group(1) if heading else line)
    return ""


def _message(text: str, turn: int, at) -> FocusItem:
    return FocusItem(kind="message", label=_first_line(text), value=text.strip(), turn=turn, at=at)


def build(conversation: Conversation) -> Focus:
    """Every delivered thing, newest message first, each message's own lines in the order sent."""
    items: list[FocusItem] = []
    for index in reversed(range(len(conversation.turns))):
        turn = conversation.turns[index]
        if turn.role != "assistant" or not turn.text.strip():
            continue
        group = f"t{index}"
        items.append(FocusItem(kind="message", label=_message(turn.text, index, turn.at).label,
                               value=turn.text.strip(), turn=index, group=group, at=turn.at))
        for line in turn.text.splitlines():
            bullet = _BULLET.match(line)
            if bullet:
                items.append(FocusItem(kind="item", label=_label(bullet.group(1)), value=bullet.group(1).strip(),
                                       turn=index, group=group, at=turn.at))
        for link in dict.fromkeys(_LINK.findall(turn.text)):
            items.append(FocusItem(kind="link", label=link, value=link, turn=index, group=group, at=turn.at))
    return Focus(items=tuple(items))


def newest_message(focus: Focus) -> Optional[FocusItem]:
    """The last thing the assistant delivered, which is what a bare "it" usually means."""
    for item in focus.items:
        if item.kind == "message":
            return item
    return None


def items_of(focus: Focus, item: FocusItem) -> tuple[FocusItem, ...]:
    """The lines of the message ``item`` belongs to, in the order they were delivered."""
    if item.kind == "item":
        return tuple(entry for entry in focus.items if entry.group == item.group and entry.kind == "item")
    return focus.in_group(item.group)


def before(focus: Focus, item: FocusItem) -> Optional[FocusItem]:
    """The line delivered before ``item`` - what "the one before it" means.

    When ``item`` is the first line there is nothing above it, so the nearest line in the other
    direction is taken instead: a person pointing at a neighbour of the thing they refused means
    the only neighbour there is. The note says which one was chosen, so the turn can see it.
    """
    siblings = items_of(focus, item)
    for index, entry in enumerate(siblings):
        if entry.value == item.value:
            if index > 0:
                return siblings[index - 1]
            return siblings[1] if len(siblings) > 1 else None
    return None


def previous_message(focus: Focus, item: FocusItem) -> Optional[FocusItem]:
    """The message delivered before ``item``'s, for a "before" that has no lines to step through."""
    seen = False
    for entry in focus.items:
        if entry.kind != "message":
            continue
        if seen:
            return entry
        if entry.group == item.group:
            seen = True
    return None


def distinctive(text: str) -> set[str]:
    """The words that say what a thing is, as opposed to the ones that only hold a sentence up."""
    return {word for word in tokens(text)
            if len(word) > 2 and word not in FRAME and bare(word) not in FRAME}


def match(text: str, focus: Focus, *, floor: int = 1) -> Optional[FocusItem]:
    """The delivered thing he named in his own words, by the words that say what it is.

    "the video from yesterday" finds the line about yesterday's video by the one word they share;
    a clause that names nothing on the table finds nothing, which is how the layer knows it is not
    looking at a reference at all. Ties go to the newest, because that is the one in his head.
    """
    words = distinctive(text)
    if not words:
        return None
    best: Optional[FocusItem] = None
    best_shared = floor - 1
    for item in focus.items:
        shared = len(words & distinctive(item.label))
        if shared > best_shared:
            best, best_shared = item, shared
    return best


def payload(item: FocusItem) -> str:
    """What a slot takes from a delivered thing: the thing itself, without the chatter around it.

    A message's own closing question ("want more detail?") is not part of what he asked to be
    reminded of, so a message contributes its heading and its lines, and one line contributes
    itself.
    """
    if item.kind != "message":
        return item.label
    return item.value
