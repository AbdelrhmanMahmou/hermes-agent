"""Every feed, one list, and an honest account of what did not answer.

Three things happen here and nothing else: each feed is asked on its own so one failure cannot take
the list with it, entries that land on the same store page are folded into one, and the report says
which feed is missing and which store simply had nothing today.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Callable, Optional

from freegames import epic, gamerpower, steam
from freegames.http import SourceError
from freegames.model import (
    AGGREGATOR_ONLY,
    KEEP,
    TRIAL,
    UNCLEAR,
    WEEKEND,
    Discount,
    Offer,
    SourceResult,
)

logger = logging.getLogger(__name__)

# The store's own feed knows more about its own offer than an aggregator does, so it is asked first
# and wins a duplicate. GamerPower covers the stores that publish nothing.
SOURCES: tuple[tuple[str, Callable[[], list[Offer]]], ...] = (
    ("epic", epic.offers),
    ("steam", steam.offers),
    ("gamerpower", gamerpower.offers),
)
PRIORITY = {name: index for index, (name, _) in enumerate(SOURCES)}

# Stores he named, so "nothing today" is said out loud instead of looking like a store nobody asked.
WATCHED_STORES = (
    "Epic Games", "Steam", "GOG", "Prime Gaming", "itch.io",
    "Xbox", "IndieGala", "Ubisoft", "Humble Bundle", "STOVE",
)
# Stores with no public feed of their own: their entries can only come through GamerPower.
AGGREGATED_ONLY = ("GOG", "Prime Gaming", "itch.io", "IndieGala", "STOVE", "Xbox")
# Stores whose own feed is read here: an aggregator entry they do not confirm is not a giveaway we
# can promise, so it is shown as unconfirmed rather than as something he can count on.
OFFICIAL_FEEDS = ("Epic Games", "Steam")

_KIND_ORDER = {KEEP: 0, UNCLEAR: 1, WEEKEND: 2, TRIAL: 2}


@dataclass(frozen=True, slots=True)
class Report:
    """One morning's answer: the offers, the deep discounts, and what could not be checked."""

    offers: tuple[Offer, ...]
    sources: tuple[SourceResult, ...]
    discounts: tuple[Discount, ...]
    generated_at: datetime

    @property
    def keep(self) -> tuple[Offer, ...]:
        return tuple(offer for offer in self.offers if offer.kind == KEEP)

    @property
    def unclear(self) -> tuple[Offer, ...]:
        return tuple(offer for offer in self.offers if offer.kind == UNCLEAR)

    @property
    def excluded(self) -> tuple[Offer, ...]:
        """Free weekends and trials: free, and not his to keep."""
        return tuple(offer for offer in self.offers if offer.kind in (WEEKEND, TRIAL))

    @property
    def missing(self) -> tuple[SourceResult, ...]:
        return tuple(result for result in self.sources if not result.ok)

    def store_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for offer in self.offers:
            counts[offer.store] = counts.get(offer.store, 0) + 1
        return counts

    def silent_stores(self) -> tuple[str, ...]:
        counts = self.store_counts()
        return tuple(store for store in WATCHED_STORES if not counts.get(store))


def _pick_kind(first: Offer, second: Offer) -> tuple[str, str]:
    """The more cautious of the two readings: a weekend never becomes a giveaway by merging."""
    for kind in (WEEKEND, TRIAL, KEEP):
        for offer in (first, second):
            if offer.kind == kind:
                return kind, offer.reason
    return UNCLEAR, first.reason


def _merge(first: Offer, second: Offer) -> Offer:
    primary, secondary = sorted(
        (first, second), key=lambda offer: PRIORITY.get(offer.source, len(PRIORITY))
    )
    kind, reason = _pick_kind(primary, secondary)
    return Offer(
        store=primary.store,
        title=primary.title,
        kind=kind,
        reason=reason,
        claim_url=primary.claim_url,
        source=primary.source,
        direct=primary.direct,
        ends_at=primary.ends_at or secondary.ends_at,
        ends_date=primary.ends_date or secondary.ends_date,
        ends_text=primary.ends_text or secondary.ends_text,
        worth=primary.worth or secondary.worth,
    )


def _keys(offer: Offer) -> list[str]:
    """Both ways two feeds can name the same giveaway: the page it lands on, and the game itself."""
    keys = [offer.url_key]
    if offer.name_key not in keys:
        keys.append(offer.name_key)
    return keys


def _confirm(offers: list[Offer]) -> list[Offer]:
    """Downgrade an aggregator-only claim about a store we can ask directly."""
    confirmed = {offer.name_key for offer in offers if offer.source != "gamerpower"}
    out: list[Offer] = []
    for offer in offers:
        if (
            offer.source == "gamerpower"
            and offer.store in OFFICIAL_FEEDS
            and offer.kind == KEEP
            and offer.name_key not in confirmed
        ):
            out.append(
                Offer(
                    store=offer.store,
                    title=offer.title,
                    kind=UNCLEAR,
                    reason=AGGREGATOR_ONLY,
                    claim_url=offer.claim_url,
                    source=offer.source,
                    direct=offer.direct,
                    ends_at=offer.ends_at,
                    ends_date=offer.ends_date,
                    ends_text=offer.ends_text,
                    worth=offer.worth,
                )
            )
            continue
        out.append(offer)
    return out


def _dedupe(offers: list[Offer]) -> list[Offer]:
    """One entry per giveaway, whichever feed found it first and however it named the link."""
    index: dict[str, str] = {}
    best: dict[str, Offer] = {}
    for offer in offers:
        keys = _keys(offer)
        target = next((index[key] for key in keys if key in index), None)
        if target is None:
            target = keys[0]
            best[target] = offer
        else:
            best[target] = _merge(best[target], offer)
        for key in keys:
            index[key] = target
    return sorted(
        best.values(),
        key=lambda offer: (
            _KIND_ORDER.get(offer.kind, 3),
            not offer.ends_known,
            offer.store.lower(),
            offer.title.lower(),
        ),
    )


def _ask(name: str, fetcher: Callable[[], list[Offer]]) -> tuple[list[Offer], SourceResult]:
    try:
        rows = fetcher()
    except SourceError as err:
        logger.info("free games: %s did not answer (%s)", name, err)
        return [], SourceResult(name=name, ok=False, count=0, error=str(err))
    except Exception as err:  # a feed's own bug must not cost the other two
        logger.warning("free games: %s failed", name, exc_info=True)
        return [], SourceResult(name=name, ok=False, count=0, error=f"{type(err).__name__}: {err}")
    return rows, SourceResult(name=name, ok=True, count=len(rows))


def collect(*, with_discounts: bool = True, now: Optional[datetime] = None) -> Report:
    """Ask every feed, merge, and report - never hiding a feed that did not answer."""
    offers: list[Offer] = []
    results: list[SourceResult] = []
    for name, fetcher in SOURCES:
        rows, result = _ask(name, fetcher)
        offers.extend(rows)
        results.append(result)
    discounts: list[Discount] = []
    if with_discounts:
        try:
            discounts = steam.discounts()
        except Exception:  # the discounts are secondary: a failure here costs only that section
            logger.warning("free games: steam discounts unavailable", exc_info=True)
            discounts = []
    return Report(
        offers=tuple(_confirm(_dedupe(offers))),
        sources=tuple(results),
        discounts=tuple(discounts),
        generated_at=now or datetime.now(UTC),
    )
