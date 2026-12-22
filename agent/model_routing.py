"""Which model answers which kind of work: one table, a deterministic step, the cheapest capable.

Every caller that picks a model for itself is a place the price can quietly drift upward. This is
the one place instead: a table that says what each class of work needs, a first step that answers
without a model call at all where the work is already known (a cache hit, a pattern the parser
recognised), and a chooser that takes the cheapest candidate that can actually do the job.

Two rules the table encodes:

- **Deterministic before cheap.** Work that a cache or a parser can answer is not sent to a model,
  whatever the model costs. ``Route.deterministic`` rows return no model at all.
- **Unknown work never lands on the cheapest.** A class the table does not name takes ``DEFAULT``
  (standard), so a new caller cannot quietly downgrade itself to a model that cannot do the job.

Cheapest is by the price of a prompt token from the pricing snapshot the rest of the code already
reads; a candidate with no known price is never chosen over one that has a price.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable, Literal, Optional

from utils.env import is_truthy_value

Tier = Literal["cheap", "standard", "frontier"]
_TIER_ORDER: dict[str, int] = {"cheap": 0, "standard": 1, "frontier": 2}


@dataclass(frozen=True)
class Route:
    """What one class of work needs: the least tier that can do it, and whether it needs a model."""

    needs: Tier
    deterministic: bool = False


@dataclass(frozen=True)
class Candidate:
    """A model a caller could use: what it is, how capable it is, and the route that reaches it.

    The route fields are carried through to the decision unchanged. A caller that switches model
    without switching its endpoint, key and wire mode would be sending one provider's model name to
    another provider, which is the failure this shape exists to make impossible."""

    model: str
    tier: Tier
    provider: str = ""
    base_url: str = ""
    api_key: str = ""
    api_mode: str = ""


@dataclass(frozen=True)
class Decision:
    """What to use. ``candidate`` is None when the work needs no model call, or when nothing fits."""

    model: Optional[str]
    deterministic: bool
    reason: str
    candidate: Optional[Candidate] = None

    def route(self) -> dict[str, str]:
        """The chosen route as keyword arguments a caller can hand straight to its transport."""
        if self.candidate is None:
            return {}
        return {
            key: value
            for key, value in (
                ("provider", self.candidate.provider),
                ("base_url", self.candidate.base_url),
                ("api_key", self.candidate.api_key),
                ("api_mode", self.candidate.api_mode),
            )
            if value
        }


# The decision table. Every row is a class of work the bot does, not a call site.
ROUTES: dict[str, Route] = {
    # Answered without a model: a cache hit, or a pattern the parser already recognised.
    "cache_hit": Route("cheap", deterministic=True),
    "parsed": Route("cheap", deterministic=True),
    # Small, bounded judgement: no reasoning to speak of, so the cheapest capable model is right.
    "classify": Route("cheap"),
    "summarize": Route("cheap"),
    "extract": Route("cheap"),
    "title": Route("cheap"),
    # Conversation and tool driving: needs to hold the thread, not to be the strongest model.
    "chat": Route("standard"),
    "tools": Route("standard"),
    # Code changes and plans: the place where a cheap model costs more than it saves.
    "code": Route("frontier"),
}
DEFAULT = Route("standard")


# Which auxiliary task is which class of work. The auxiliary path asks this table instead of keeping
# its own list, so a task's row and its routing cannot drift apart. A task the map does not name has
# no row: it keeps the model it already had, and an unrecognised name can never be quietly cheapened.
AUX_TASK_CLASSES: dict[str, str] = {
    "title_generation": "title",
    "monitor": "summarize",
    "profile_describer": "summarize",
    "goal_judge": "classify",
    "triage_specifier": "classify",
    "group_router": "classify",
    "approval": "classify",
    "presence_check": "classify",
    "reply_register": "classify",
    # Compression is mapped here so the table answers for it too, but its route is adopted only
    # through its lane certification (agent/compression_routing.py), never by the generic step.
    "compression": "summarize",
}


def class_of_aux_task(task: str) -> str:
    """The class of work an auxiliary task is, or "" when the table has no row for it."""
    return AUX_TASK_CLASSES.get(str(task or ""), "")


# The one auxiliary task that keeps the main model here: compression adopts a route only through its
# lane certification (agent/compression_routing.py), and a cheap model that cannot certify its lane
# would cost more than it saves.
_AUX_TASKS_NOT_ROUTED_CHEAP = frozenset({"compression"})

# Auxiliary tasks that run on the provider's cheap model instead of the main model: every task whose
# class the table classes as cheap, minus the one above. A task with no row is absent, so an
# unrecognised task keeps the model it already had.
CHEAP_AUX_TASKS: frozenset[str] = frozenset(
    task
    for task in AUX_TASK_CLASSES
    if ROUTES[AUX_TASK_CLASSES[task]].needs == "cheap"
    and task not in _AUX_TASKS_NOT_ROUTED_CHEAP
)


def aux_task_runs_cheap(task: Optional[str], prefer_fast_model: object = None) -> bool:
    """Whether an auxiliary task runs on the cheap model, and its own config has not said otherwise."""
    if str(task or "") not in CHEAP_AUX_TASKS:
        return False
    if prefer_fast_model is None:
        return True
    return is_truthy_value(prefer_fast_model, default=False)


# Model families whose tier is known by name. Anything else is "standard": a model the table cannot
# place is never assumed cheap, so an unrecognised name can only ever keep the behaviour it has.
_CHEAP_MARKERS = ("haiku", "mini", "nano", "flash", "lite", "small", "instant")
_FRONTIER_MARKERS = ("opus", "o3", "o4", "pro", "ultra")


def tier_of(model: str) -> Tier:
    """How capable a model is, by family name: cheap, frontier, or standard when unknown."""
    name = str(model or "").lower()
    if any(marker in name for marker in _CHEAP_MARKERS):
        return "cheap"
    if any(marker in name for marker in _FRONTIER_MARKERS):
        return "frontier"
    return "standard"


def route_for(task_class: str) -> Route:
    """The row for a class of work; an unnamed class takes the default rather than the cheapest."""
    return ROUTES.get(task_class, DEFAULT)


def price_of(model: str, provider: str = "") -> Optional[float]:
    """USD per million prompt tokens from the pricing snapshot, or None when it is unknown.

    The provider matters: the same model id can resolve to different prices, and several routes
    only resolve at all when their provider is named."""
    try:
        from agent.usage_pricing import get_pricing_entry

        entry = get_pricing_entry(model, provider=provider or None)
        cost = getattr(entry, "input_cost_per_million", None)
        return float(cost) if cost is not None else None
    except (ImportError, OSError, LookupError, TypeError, ValueError):
        # No pricing snapshot, no entry for the model, a lookup that reached the network and did
        # not answer, or a cost that is not a number: the candidate is unpriced, and the table
        # ranks an unpriced candidate below every priced one instead of guessing a price.
        return None


def choose(
    task_class: str,
    candidates: Iterable[Candidate],
    *,
    price: Callable[..., Optional[float]] = price_of,
) -> Decision:
    """The model to use for *task_class*: none at all when it is deterministic, else the cheapest
    capable candidate. No capable candidate returns a Decision with no model and says why, so the
    caller keeps whatever it had rather than being handed something that cannot do the job."""
    route = route_for(task_class)
    if route.deterministic:
        return Decision(None, True, f"{task_class} is answered without a model call")
    capable = [c for c in candidates if _TIER_ORDER[c.tier] >= _TIER_ORDER[route.needs]]
    if not capable:
        return Decision(
            None,
            False,
            f"no candidate reaches the {route.needs} tier {task_class} needs",
        )
    priced = [(price(c.model, c.provider), index, c) for index, c in enumerate(capable)]
    known = [row for row in priced if row[0] is not None]
    if not known:
        # Nothing priced: keep the caller's own order rather than inventing a ranking.
        return Decision(
            capable[0].model,
            False,
            f"no candidate has a known price; first in order for {task_class}",
            capable[0],
        )
    cost, _, chosen = min(known, key=lambda row: (row[0], row[1]))
    return Decision(
        chosen.model,
        False,
        f"cheapest {chosen.tier} model for {task_class} at {cost}/M prompt tokens",
        chosen,
    )
