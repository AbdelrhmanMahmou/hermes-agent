"""The entry point: read one message, and say what the turn should receive for it.

Two things can come out of a reading, and both are cheap:

* a **question** that ends the turn. The message was understood, one piece of it is his, and the
  reply is that question - so no model is spent deciding what to do, and none is spent guessing an
  hour. The question is written down first (``pending``), so the message that answers it completes
  the same intent instead of starting over.
* a **note** that rides the turn. What "it" means, what he rejected, and - when the reading is
  complete - the exact call to make. The note is context for the turn, never a change to what he
  said: the transcript keeps his words, which is what makes a later "what did I say" answerable.

Nothing else is returned for a message the layer has nothing to add to, which is most of them.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Callable, Optional

from awareness import capabilities, pending as pending_mod
from awareness.model import ACT, ASK, CARRY, Conversation, Reading
from awareness.read import read

logger = logging.getLogger(__name__)

MAX_NOTE_CHARS = 900
_HEADER = "[what he means]"


@dataclass(frozen=True, slots=True)
class TurnReading:
    """What the turn gets for one message: a question to send instead, or a note to read."""

    question: Optional[str] = None
    note: Optional[str] = None
    reading: Optional[Reading] = None

    @property
    def ends_turn(self) -> bool:
        return self.question is not None


def _quote(value: Any, limit: int = 80) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[:limit].rstrip() + "…"


def _reference_lines(reading: Reading) -> list[str]:
    lines: list[str] = []
    for reference in reading.references:
        item = reference.resolved
        if item is None:
            continue
        back = reference.turns_back
        where = [f"{back} turn{'s' if back > 1 else ''} back" if back else "this turn"]
        if item.kind == "message" and reference.count:
            where.append(f"{reference.count} items")
        label = _quote(item.label or item.value)
        if reference.rejected:
            lines.append(f'- he rejected "{_quote(reference.text)}" = {label} ({", ".join(where)})')
        else:
            lines.append(f'- "{_quote(reference.text)}" = {label} ({", ".join(where)})')
    return lines


def _intent_lines(intent) -> list[str]:
    """The call the turn would make, one argument per line, long values cut to a readable size."""
    capability = capabilities.get(intent.capability)
    tool = capability.tool if capability is not None else intent.capability
    lines = [f"- he is asking for: {intent.capability} {intent.action} (tool {tool})"]
    for name, value in intent.slots.items():
        if value in ("", None) or name == "language":
            continue
        lines.append(f"    {name}: {_quote(value, 160)}")
    return lines


def note_for(reading: Reading) -> str:
    """The note the turn reads: the references it was missing, and the call it does not have to work out."""
    lines = _reference_lines(reading)
    if reading.intent is not None:
        lines.extend(_intent_lines(reading.intent))
        if reading.kind == ACT:
            lines.append("- everything it needs is here: make that call as read, do not ask him again.")
        elif reading.intent.missing:
            lines.append(f"- still missing: {', '.join(reading.intent.missing)} - his to give, so ask.")
    if not lines:
        return ""
    note = "\n".join([_HEADER, *lines])
    return note[:MAX_NOTE_CHARS]


def question_for(reading: Reading) -> Optional[str]:
    return reading.question.text if reading.question is not None else None


def _zone(explicit: Optional[str]) -> str:
    if explicit:
        return explicit
    try:
        from hermes_time import get_timezone_name

        return get_timezone_name() or "UTC"
    except Exception:  # a CLI or a test with no configured zone is still a zone: UTC
        logger.debug("awareness: no configured zone, using UTC", exc_info=True)
        return "UTC"


def _route() -> dict[str, Any]:
    try:
        from gateway.session_context import get_session_env

        return {
            "platform": get_session_env("HERMES_SESSION_PLATFORM", "") or "",
            "chat_id": str(get_session_env("HERMES_SESSION_CHAT_ID", "") or ""),
            "thread_id": str(get_session_env("HERMES_SESSION_THREAD_ID", "") or "") or None,
        }
    except Exception:  # no session context (a CLI, a test): nothing to route back to
        logger.debug("awareness: no session context for the route", exc_info=True)
        return {"platform": "", "chat_id": "", "thread_id": None}


def _identity(source) -> Any:
    from gateway.user_scope import GUEST, Identity

    platform = str(getattr(source, "platform", "") or "").split(".")[-1].lower()
    return Identity(platform, str(getattr(source, "user_id", "") or "") or "unknown", GUEST)


def _scope(source):
    from gateway.user_scope import UserScope

    scope = UserScope(_identity(source))
    return scope if scope.allows("utility") else None


def before_turn(
    event,
    source,
    history=None,
    *,
    now: Optional[datetime] = None,
    zone: Optional[str] = None,
    judge_fn: Optional[Callable] = None,
) -> TurnReading:
    """Read this turn's message for this speaker; a refusal to read is silence, never an error."""
    moment = now or datetime.now(UTC)
    try:
        scope = _scope(source)
    except Exception:  # a blocked or unreadable speaker hears nothing from this layer
        logger.debug("awareness: no scope for this speaker", exc_info=True)
        return TurnReading()
    if scope is None:
        return TurnReading()
    open_question = None
    try:
        open_question = pending_mod.load(scope, now=moment)
    except Exception:
        logger.debug("awareness: open question unreadable", exc_info=True)
    reading = read(
        str(getattr(event, "text", "") or ""),
        conversation=Conversation.from_history(history),
        now=moment,
        zone=_zone(zone),
        pending=open_question,
        judge_fn=judge_fn,
        route=_route(),
    )
    if reading.kind == ASK and reading.question is not None:
        _remember(scope, reading, moment)
        return TurnReading(question=reading.question.text, reading=reading)
    if reading.kind in (CARRY, ACT):
        if open_question is not None:
            pending_mod.clear(scope)
        return TurnReading(note=note_for(reading), reading=reading)
    return TurnReading(reading=reading)


def _remember(scope, reading: Reading, moment: datetime) -> None:
    """Write the question down before it is sent, so the answer can complete it later."""
    try:
        pending_mod.save(
            scope,
            pending_mod.Pending(
                intent=reading.intent,
                question=reading.question.text,
                missing=reading.question.missing,
                language=reading.question.language,
                asked_at=moment,
                route=_route(),
            ),
            identity={"platform": scope.identity.platform, "user_id": scope.identity.user_id,
                      "role": scope.identity.role, "key": scope.identity.key},
        )
    except Exception:  # a question that could not be written down is still worth asking
        logger.warning("awareness: could not record the question asked", exc_info=True)
