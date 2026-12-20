"""Which of today's items earn a place, and which do not.

This is where the understanding lives, and it is mostly arithmetic on purpose: the source's own
weight, raised or lowered by what this person has acted on before, raised again when the thing ends
today, lowered every time it has already been sent and every time it was passed over. What clears
its source's floor is sent. What does not is dropped - and when nothing clears, the brief says so
instead of padding itself with the least-bad items.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Callable, Iterable, Optional

from briefing import interest
from briefing.model import Item, Section, SourceFeed
from briefing.sources import SourceSpec, declared

logger = logging.getLogger(__name__)

JUDGE_BAND = 0.6
REPEAT_STEP, REPEAT_MAX = 0.3, 0.6
PASSED_STEP = 0.1
URGENT_TODAY, URGENT_SOON = 1.3, 1.15


def urgency(item: Item, today: date) -> float:
    """A thing that ends today matters more today than the same thing did yesterday."""
    ends = item.ends_date
    if not ends and item.ends_at:
        ends = str(item.ends_at)[:10]
    if not ends:
        return 1.0
    try:
        day = date.fromisoformat(ends)
    except ValueError:
        return 1.0
    if day <= today:
        return URGENT_TODAY
    return URGENT_SOON if (day - today).days <= 1 else 1.0


def repetition(history: dict, key: str) -> float:
    """Already sent, or sent and passed over: the same thing is worth less each time."""
    record = history.get(key) or {}
    sent = int(record.get("sent") or 0)
    passed = int(record.get("passed") or 0)
    return min(REPEAT_MAX, REPEAT_STEP * sent) + PASSED_STEP * min(passed, 3)


def score(item: Item, weights: dict[str, float], today: date, history: dict) -> float:
    """One item's place-value today: the source's weight, adjusted by this person's own history."""
    bonus, _ = interest.learned(weights, item)
    value = item.weight * (1.0 + bonus) * urgency(item, today) - repetition(history, item.key)
    return max(0.0, round(value, 4))


@dataclass(frozen=True, slots=True)
class Selection:
    """The brief's content, and the honest count of what it left out."""

    sections: tuple[Section, ...]
    considered: int = 0
    dropped: int = 0
    judged: bool = False
    scores: dict[str, float] = field(default_factory=dict)

    @property
    def items(self) -> tuple[Item, ...]:
        return tuple(item for section in self.sections for item in section.items)

    @property
    def quiet(self) -> bool:
        """Nothing earned a place: the brief says so in one line instead of padding itself."""
        return not self.items


def _cap(spec: SourceSpec, scored: list[tuple[float, Item]]) -> tuple[list[Item], dict[str, int]]:
    """The best of each group, in the source's own group order, and what the cap left out."""
    kept: list[Item] = []
    dropped: dict[str, int] = {}
    order = list(spec.group_order())
    for group in order + sorted({item.group for _, item in scored} - set(order)):
        rows = sorted(
            (row for row in scored if row[1].group == group),
            key=lambda row: (-row[0], row[1].title.lower()),
        )
        limit = spec.cap_for(group)
        kept.extend(item for _, item in rows[:limit])
        if len(rows) > limit:
            dropped[group] = len(rows) - limit
    return kept, dropped


def _judge_band(
    band: list[tuple[float, Item]],
    judge_fn: Optional[Callable],
    weights: dict[str, float],
) -> tuple[list[tuple[float, Item]], bool]:
    """The borderline items a source asked judgement on, and whether that judgement ran."""
    if not band or judge_fn is None:
        return [], False
    try:
        keep, ran = judge_fn([item for _, item in band], criteria=", ".join(interest.positives(weights)))
    except Exception:  # a judgement that cannot run keeps nothing: the rules decide alone
        logger.warning("brief: judgement failed; keeping only what the rules settled", exc_info=True)
        return [], False
    return [row for row in band if row[1].key in keep], ran


def select(
    feeds: dict[str, SourceFeed],
    weights: dict[str, float],
    *,
    today: date,
    history: dict,
    judge_fn: Optional[Callable] = None,
) -> Selection:
    """Every source's items through the filter: kept, capped, or dropped with a reason to say so."""
    sections: list[Section] = []
    considered = dropped_total = 0
    judged = False
    scores: dict[str, float] = {}
    for spec in declared():
        feed = feeds.get(spec.name)
        if feed is None:
            continue
        clear: list[tuple[float, Item]] = []
        band: list[tuple[float, Item]] = []
        lost: dict[str, int] = {}
        for item in feed.items:
            considered += 1
            value = score(item, weights, today, history)
            scores[item.key] = value
            if value >= spec.floor:
                clear.append((value, item))
            elif spec.judge and value >= spec.floor * JUDGE_BAND:
                band.append((value, item))
            else:
                lost[item.group] = lost.get(item.group, 0) + 1
        kept_band, ran = _judge_band(band, judge_fn, weights)
        judged = judged or ran
        kept_keys = {item.key for _, item in kept_band}
        for _, item in band:
            if item.key not in kept_keys:
                lost[item.group] = lost.get(item.group, 0) + 1
        kept, capped = _cap(spec, clear + kept_band)
        for group, count in capped.items():
            lost[group] = lost.get(group, 0) + count
        dropped_total += sum(lost.values())
        sections.append(
            Section(source=spec.name, items=tuple(kept), feed=feed, dropped=lost)
        )
    return Selection(
        sections=tuple(section for section in sections if section.items),
        considered=considered,
        dropped=dropped_total,
        judged=judged,
        scores=scores,
    )
