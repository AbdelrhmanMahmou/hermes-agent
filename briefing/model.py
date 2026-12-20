"""One item, one source's answer, and the brief that reaches the person.

A source answers with :class:`SourceFeed` - the items it found, plus whatever it needs to say about
itself (a feed that failed, a store with nothing, a discount section). Everything downstream works on
:class:`Item`: the filter decides which items survive, the renderer prints the survivors in the order
their source declared. Nothing here knows what a game is, which is the point.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def zone(name: str):
    """The named zone, or UTC for a name the system does not know."""
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


@dataclass(frozen=True, slots=True)
class RenderCtx:
    """Everything a line needs to be written for one person at one moment."""

    language: str = "ar"
    zone_name: str = "Africa/Cairo"
    now: datetime = field(default_factory=lambda: datetime.now(UTC))

    @property
    def local(self) -> datetime:
        """The same moment in the person's own zone: every date and hour is written from this."""
        return self.now.astimezone(zone(self.zone_name))


@dataclass(frozen=True, slots=True)
class Item:
    """One thing a source found, and the few facts the filter and the renderer need.

    ``key`` is the item's stable identity inside its source (the store page, the article link), so a
    thing seen yesterday is recognised today. ``weight`` is the source's own estimate of how much it
    matters today; the filter may only adjust it, never invent one. ``payload`` is the source's own
    object, kept for its own line renderer - the engine never reads inside it.
    """

    source: str
    key: str
    title: str
    url: str = ""
    group: str = "default"
    weight: float = 0.5
    tags: tuple[str, ...] = ()
    ends_at: Optional[str] = None
    ends_date: Optional[str] = None
    payload: Any = None


@dataclass(frozen=True, slots=True)
class SourceFeed:
    """What one source answered this morning: its items, and its own object for the notes."""

    items: tuple[Item, ...]
    extra: Any = None
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.error is None


@dataclass(frozen=True, slots=True)
class Section:
    """One source's part of the brief: the items that survived, in the source's own groups."""

    source: str
    items: tuple[Item, ...]
    feed: SourceFeed
    dropped: dict[str, int] = field(default_factory=dict)
