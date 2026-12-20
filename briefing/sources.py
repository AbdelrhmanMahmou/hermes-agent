"""The declared sources, and the one table that knows them.

A source is a declaration, not a feature: a name, the words for its heading, a fetch that answers
with :class:`~briefing.model.SourceFeed`, and how to write one of its items. Adding one is a
``register(...)`` line beside the module that reads it - no new tool, no new setting, no change to
the filter, the schedule or the renderer.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Callable, Optional

from briefing.model import Item, RenderCtx, SourceFeed

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SourceSpec:
    """One declared source.

    ``floor`` is the score an item needs to be sent at all; ``group_cap`` caps how many of a group
    survive, because a source that finds forty things must not push forty through. ``judge`` asks for
    the one cheap model call the filter is allowed, and only for the items that land between
    ``floor * JUDGE_BAND`` and ``floor`` - the ones no rule can settle.
    """

    name: str
    label: dict[str, str]
    fetch: Callable[[], SourceFeed]
    render_line: Callable[[Item, RenderCtx], str]
    groups: dict[str, dict[str, str]] = field(default_factory=dict)
    render_notes: Optional[Callable[[SourceFeed, RenderCtx], tuple[str, ...]]] = None
    render_dropped: Optional[Callable[[str, int, RenderCtx], Optional[str]]] = None
    floor: float = 0.5
    group_cap: dict[str, int] = field(default_factory=dict)
    default_cap: int = 6
    judge: bool = False
    order: int = 100

    def label_for(self, language: str) -> str:
        return self.label.get(language) or self.label.get("ar") or self.name

    def group_heading(self, group: str, language: str) -> str:
        """The heading a group prints under, or nothing for a group the source did not name."""
        return (self.groups.get(group) or {}).get(language) or ""

    def group_order(self) -> tuple[str, ...]:
        return tuple(self.groups)

    def cap_for(self, group: str) -> int:
        return int(self.group_cap.get(group, self.default_cap))


SOURCES: dict[str, SourceSpec] = {}
_LOADED = False


def _load() -> None:
    """Import the modules that declare their sources, once; importing them is what declares them."""
    global _LOADED
    if _LOADED:
        return
    _LOADED = True
    from briefing import source_freegames, source_rss  # registration is the import


def register(spec: SourceSpec) -> SourceSpec:
    """Declare one source; a second declaration under the same name replaces it."""
    if not spec.name:
        raise ValueError("a brief source needs a name")
    SOURCES[spec.name] = spec
    return spec


def get(name: str) -> Optional[SourceSpec]:
    _load()
    return SOURCES.get(name)


def declared() -> tuple[SourceSpec, ...]:
    """Every declared source, in the order the brief prints them."""
    _load()
    return tuple(sorted(SOURCES.values(), key=lambda spec: (spec.order, spec.name)))


def names() -> tuple[str, ...]:
    return tuple(spec.name for spec in declared())
