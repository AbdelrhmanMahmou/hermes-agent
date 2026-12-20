"""What the agent can do, declared by the meanings it consumes rather than the words for it.

A capability is a declaration, not a feature: a name, the tool and action it turns into, the
meanings it takes, the ones it cannot run without, and the meanings that pick it over a sibling.
Adding one is a ``register(...)`` line - no change to the reader, the questions or the notes, the
same shape as ``briefing/sources.py``.

The one thing a capability may not declare is a phrase. "Remind me" is not how the reminder is
found; a reference to something already on the table plus a moment is. That is why there is no
entry here for the daily brief: it never acts on something already delivered, it acts on the world,
and a table that claimed it would make the layer speak on messages it has no business reading.
"""

from __future__ import annotations

from awareness.model import TIME, RECURRENCE, Capability, Extraction

# The meanings that make a message a scheduled one. A message without either is read and handed
# over, never acted on: what to do with "send me that" is the turn's judgement, not this layer's.
SCHEDULED = frozenset({TIME, RECURRENCE})

CAPABILITIES: dict[str, Capability] = {}


def register(capability: Capability) -> Capability:
    """Declare one capability; a second declaration under the same name replaces it."""
    if not capability.name:
        raise ValueError("a capability needs a name")
    CAPABILITIES[capability.name] = capability
    return capability


def declared() -> tuple[Capability, ...]:
    return tuple(CAPABILITIES[name] for name in sorted(CAPABILITIES))


def get(name: str) -> Capability | None:
    return CAPABILITIES.get(name)


def coverage(capability: Capability, kinds: frozenset[str]) -> float:
    """How much of what it consumes the message actually carried."""
    if not capability.consumes:
        return 0.0
    return len(set(capability.consumes) & kinds) / len(capability.consumes)


def candidates(extraction: Extraction) -> tuple[Capability, ...]:
    """The capabilities this message could be about, best first.

    A capability is in the running when the message carried something it consumes and nothing it
    treats as decisive is missing: a repetition is what separates "do it again tomorrow" from
    "do it once", so a capability that needs one is not a candidate for a message without one.
    """
    kinds = extraction.kinds()
    if not kinds & SCHEDULED:
        return ()
    ranked = [capability for capability in declared()
              if kinds & set(capability.consumes) and set(capability.distinguishes) <= kinds]
    return tuple(sorted(ranked, key=lambda capability: (-coverage(capability, kinds), capability.name)))


register(Capability(
    name="reminder",
    tool="reminder",
    action="set",
    consumes=("thing", TIME),
    requires=("thing", TIME),
    description="one reminder, in this chat, at one moment",
    params=(("thing", "text"), (TIME, "when")),
))
register(Capability(
    name="recurring",
    tool="cronjob_manage",
    action="create",
    consumes=("thing", TIME, RECURRENCE),
    requires=("thing", TIME, RECURRENCE),
    description="the same thing again and again, on a schedule",
    distinguishes=(RECURRENCE,),
    params=(("thing", "prompt"), (TIME, "schedule"), (RECURRENCE, "schedule")),
))
