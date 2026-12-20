"""One offer, and the decision that matters: does it stay in his library?

A store says "free" for four different things - a giveaway he keeps, a free weekend, a trial, a
demo - and he asked for the first one only. Each source hands its own words to :func:`classify`,
which answers with the kind and a reason code; the digest prints the reason next to the entry
instead of a bare "free", so a weekend can never pass for a giveaway.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit

KEEP, WEEKEND, TRIAL, UNCLEAR = "keep", "weekend", "trial", "unclear"

# The store's own words. A weekend or trial phrase is checked first and wins: a mislabelled free
# weekend is the one mistake the person cannot catch himself, because the offer really is free.
WEEKEND_PHRASES = (
    "free weekend",
    "free-to-play weekend",
    "free to play weekend",
    "weekend free",
    "weekend only",
    "only this weekend",
    "this weekend only",
    "weekend trial",
    "free play days",
)
TRIAL_PHRASES = (
    "free trial",
    "play for free until",
    "play free until",
    "free access period",
    "beta test",
    "closed beta",
    "open beta",
    "playtest",
    "demo version",
    "free demo",
)
KEEP_PHRASES = (
    "free to keep",
    "free-to-keep",
    "yours to keep",
    "keep it forever",
    "keep it for free",
    "free forever",
    "free for good",
    "permanently free",
    "stays in your library",
    "stays in your account",
    "add it to your library",
    "added to your library",
    "free to own",
    "claim it and keep",
)

# Reason codes: the digest translates these, so a source's English wording never leaks into an
# Arabic answer and the tests can assert the decision without matching prose.
SAID_KEEP = "store_says_keep"
SAID_WEEKEND = "store_says_weekend"
SAID_TRIAL = "store_says_trial"
PRICE_ONLY = "price_only"
SOURCE_SILENT = "source_silent"
EPIC_FREE_GAME = "epic_free_game"
STEAM_FREE_TO_KEEP = "steam_free_to_keep"
KEY_TASK = "key_task"
AGGREGATOR_ONLY = "aggregator_only"


_STEAM_APP = re.compile(r"^/app/(?P<appid>\d+)")


def _flatten(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).lower()


def classify(text: str) -> tuple[str, str]:
    """``(kind, reason)`` from a source's own words about one offer."""
    haystack = _flatten(text)
    if not haystack.strip():
        return UNCLEAR, SOURCE_SILENT
    for phrase in WEEKEND_PHRASES:
        if phrase in haystack:
            return WEEKEND, SAID_WEEKEND
    for phrase in TRIAL_PHRASES:
        if phrase in haystack:
            return TRIAL, SAID_TRIAL
    for phrase in KEEP_PHRASES:
        if phrase in haystack:
            return KEEP, SAID_KEEP
    return UNCLEAR, PRICE_ONLY


@dataclass(frozen=True, slots=True)
class Offer:
    """One game a store is giving away, and everything needed to claim it in time."""

    store: str
    title: str
    kind: str
    reason: str
    claim_url: str
    source: str
    direct: bool = True
    ends_at: Optional[str] = None  # ISO 8601 with offset: an exact moment the source stated
    ends_date: Optional[str] = None  # YYYY-MM-DD: the source stated a day, not a moment
    ends_text: Optional[str] = None  # the source's own words when no day could be read
    worth: Optional[str] = None

    @property
    def ends_known(self) -> bool:
        """Whether the source actually said when the offer ends - never assumed."""
        return bool(self.ends_at or self.ends_date)

    @property
    def url_key(self) -> str:
        """The store page this offer lands on, without scheme, query or trailing slash.

        Two feeds that found the same giveaway resolve to the same page, which is what makes the
        duplicate drop out instead of being listed twice under two store names.
        """
        parts = urlsplit(self.claim_url or "")
        host = parts.netloc.lower().removeprefix("www.")
        path = re.sub(r"/+$", "", parts.path)
        app = _STEAM_APP.match(path)
        if host.endswith("steampowered.com") and app:
            # /app/5711280 and /app/5711280/Vampire_Party are the same page.
            path = f"/app/{app.group(1)}"
        if host.endswith("gamerpower.com"):
            # An aggregator link is not the offer's identity: it has to match on the game itself.
            return self.name_key
        return f"{host}{path}".lower() or self.name_key

    @property
    def name_key(self) -> str:
        """Store plus title, for entries whose link is not the store's own page."""
        title = re.sub(r"[^a-z0-9]+", "-", self.title.lower()).strip("-")
        return f"{self.store.lower()}:{title}"


@dataclass(frozen=True, slots=True)
class Discount:
    """A deep discount - secondary to the giveaways, and never mixed in with them."""

    store: str
    title: str
    percent: int
    url: str
    price: Optional[str] = None


@dataclass(frozen=True, slots=True)
class SourceResult:
    """What one feed answered: how many offers, or the reason it is missing."""

    name: str
    ok: bool
    count: int
    error: Optional[str] = None
