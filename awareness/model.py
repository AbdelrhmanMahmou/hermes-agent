"""The shapes a message passes through on its way to being understood.

A sentence becomes :class:`Meaning` (a moment, a repetition, a reference, a negation), the
references become :class:`Reference` (which of them points at something already said, and how far
back), and the whole thing becomes one :class:`Intent` - a capability, an action, the slots it
needs - or a :class:`Question` about the one piece only he can supply. :class:`Reading` is the
answer the turn receives.

Every type here is frozen: a reading is evidence about one message at one moment, and nothing
downstream should be able to edit it into looking more certain than it was.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Optional

# The meanings a message can carry. These are grammatical, not topical: a moment, a repetition,
# something pointed at, a negation, an ordinal ("the second one"). No capability owns one.
TIME, RECURRENCE, REFERENCE, NEGATION, ORDINAL = "time", "recurrence", "reference", "negation", "ordinal"

# What a reading turned out to be.
SILENT, CARRY, ASK, ACT = "silent", "carry", "ask", "act"

MAX_HISTORY_TURNS = 40


def _content_text(content: Any) -> str:
    """A stored message body as plain text, whether it is one string or a list of content blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") in (None, "text"):
                parts.append(str(block.get("text") or ""))
            elif isinstance(block, str):
                parts.append(block)
        return "\n".join(part for part in parts if part)
    return ""


@dataclass(frozen=True, slots=True)
class Turn:
    """One thing that was said in the chat, and when."""

    role: str
    text: str
    at: Optional[datetime] = None


@dataclass(frozen=True, slots=True)
class Conversation:
    """The chat as it stands before the message being read, oldest first."""

    turns: tuple[Turn, ...] = ()

    @classmethod
    def from_history(cls, history: Any, *, at: Optional[datetime] = None) -> "Conversation":
        """Read the gateway's history rows (``{"role", "content"}``) into turns, keeping the tail.

        Only what a person or the assistant actually said is kept: a tool result is evidence the
        turn already has, and a system note is not something either of them said out loud.
        """
        turns: list[Turn] = []
        for row in list(history or [])[-MAX_HISTORY_TURNS:]:
            if isinstance(row, dict):
                role, content = str(row.get("role") or ""), row.get("content")
            else:
                role, content = str(getattr(row, "role", "") or ""), getattr(row, "content", "")
            if role not in ("user", "assistant"):
                continue
            text = _content_text(content).strip()
            if text:
                turns.append(Turn(role=role, text=text, at=at))
        return cls(turns=tuple(turns))

    def with_turn(self, turn: Turn) -> "Conversation":
        """The same conversation with one more turn at the end."""
        return Conversation(turns=(*self.turns, turn)[-MAX_HISTORY_TURNS:])

    def turns_back(self, index: int) -> int:
        """How many turns ago ``index`` was, counting the newest as 0."""
        return max(0, len(self.turns) - 1 - index)

    def last_of(self, role: str) -> Optional[Turn]:
        for turn in reversed(self.turns):
            if turn.role == role:
                return turn
        return None


@dataclass(frozen=True, slots=True)
class Moment:
    """A moment the message named, and how much of one it named.

    ``complete`` is the whole point: a day without an hour ("tomorrow", "بكرة") and a part of the
    day ("الصبح") are moments a person named, and neither is an hour anybody may pick for him.
    """

    phrase: str
    at: Optional[datetime] = None
    day: Optional[date] = None
    daypart: str = ""
    complete: bool = False
    note: str = ""

    def describe(self, language: str = "ar") -> str:
        if self.complete and self.at is not None:
            return self.at.strftime("%Y-%m-%d %H:%M")
        return self.phrase or self.daypart


@dataclass(frozen=True, slots=True)
class Meaning:
    """One thing the sentence carried: its kind, the words, where they are, and what they held."""

    kind: str
    text: str
    span: tuple[int, int] = (0, 0)
    moment: Optional[Moment] = None
    number: int = 0
    detail: str = ""


@dataclass(frozen=True, slots=True)
class Extraction:
    """Everything the sentence carried, plus what is left of it that is not a meaning.

    ``residue`` is what he named that no meaning accounts for - the thing itself ("the milk",
    "الفيديو") - so a slot can be filled from his own words instead of from a guess.
    """

    meanings: tuple[Meaning, ...] = ()
    residue: str = ""
    text: str = ""

    def of(self, kind: str) -> tuple[Meaning, ...]:
        return tuple(meaning for meaning in self.meanings if meaning.kind == kind)

    def kinds(self) -> frozenset[str]:
        return frozenset(meaning.kind for meaning in self.meanings)

    @property
    def moments(self) -> tuple[Moment, ...]:
        return tuple(meaning.moment for meaning in self.of(TIME) if meaning.moment is not None)

    @property
    def recurrence(self) -> Optional[Meaning]:
        found = self.of(RECURRENCE)
        return found[0] if found else None


@dataclass(frozen=True, slots=True)
class FocusItem:
    """Something already on the table: a delivered message, one line of it, or a link."""

    kind: str  # "message" | "item" | "link"
    label: str
    value: str
    turn: int
    group: str = ""
    at: Optional[datetime] = None


@dataclass(frozen=True, slots=True)
class Focus:
    """Everything on the table, newest first, with the messages it came from kept together."""

    items: tuple[FocusItem, ...] = ()

    def newest(self) -> Optional[FocusItem]:
        return self.items[0] if self.items else None

    def messages(self) -> tuple[FocusItem, ...]:
        return tuple(item for item in self.items if item.kind == "message")

    def in_group(self, group: str) -> tuple[FocusItem, ...]:
        """One delivered message's items, in the order they were delivered."""
        return tuple(item for item in self.items if item.group == group and item.kind == "item")


@dataclass(frozen=True, slots=True)
class Reference:
    """A pointing word, and the thing it landed on - or nothing, said out loud."""

    text: str
    resolved: Optional[FocusItem] = None
    turns_back: int = 0
    how: str = ""
    rejected: bool = False
    count: int = 0


@dataclass(frozen=True, slots=True)
class Capability:
    """One thing the agent can do, declared by what it consumes rather than by the words for it.

    ``consumes`` is every meaning the action takes; ``requires`` the subset it cannot run without;
    ``distinguishes`` the meanings that pick this capability over a sibling (a repetition is what
    turns "remind me" into "do this every day"); ``params`` says which argument of the tool each
    meaning fills. ``tool`` and ``action`` are the call the layer hands the turn when the reading
    is complete - the layer never invents a tool.
    """

    name: str
    tool: str
    action: str
    consumes: tuple[str, ...]
    requires: tuple[str, ...]
    description: str
    distinguishes: tuple[str, ...] = ()
    params: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class Intent:
    """What he is asking for, what is filled, and what is still missing.

    ``about`` is what it is about in one short line, for a question or a note to name; the slots
    keep the values themselves, which are often longer than a sentence should be.
    ``filled`` keeps the provenance of each slot - which words, or which recorded fact - because a
    value nobody can point at is the thing this layer exists to stop.
    """

    capability: str
    action: str
    slots: dict[str, Any] = field(default_factory=dict)
    about: str = ""
    missing: tuple[str, ...] = ()
    filled: tuple[tuple[str, str], ...] = ()

    @property
    def complete(self) -> bool:
        return not self.missing

    def how(self, slot: str) -> str:
        return dict(self.filled).get(slot, "")


@dataclass(frozen=True, slots=True)
class Question:
    """The one piece only he can supply, asked in his own language, with nothing guessed."""

    text: str
    missing: str
    intent: Intent
    language: str = "ar"


@dataclass(frozen=True, slots=True)
class Reading:
    """The answer for one message: what it pointed at, what it wants, and what the turn receives."""

    kind: str = SILENT
    references: tuple[Reference, ...] = ()
    meanings: tuple[Meaning, ...] = ()
    intent: Optional[Intent] = None
    question: Optional[Question] = None
    note: str = ""
    judged: bool = False

    @property
    def speaks(self) -> bool:
        return self.kind != SILENT
