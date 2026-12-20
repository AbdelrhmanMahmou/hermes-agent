"""GamerPower's giveaway feed: the long tail of stores that publish no feed of their own.

GamerPower indexes giveaways across itch.io, IndieGala, GOG, Prime Gaming, STOVE, Xbox and others,
and the links it hands out are its own redirects. Each one is followed once, so the entry carries
the store's own page - the one a person can actually claim from - instead of an aggregator hop.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Optional

from freegames.http import get_json, resolve
from freegames.model import KEY_TASK, UNCLEAR, Offer, classify

API = "https://www.gamerpower.com/api/giveaways"

STORES = {
    "epic games": "Epic Games",
    "epic": "Epic Games",
    "steam": "Steam",
    "gog": "GOG",
    "itchio": "itch.io",
    "itch.io": "itch.io",
    "indiegala": "IndieGala",
    "stove": "STOVE",
    "xbox": "Xbox",
    "microsoft": "Microsoft Store",
    "ubisoft": "Ubisoft",
    "humble": "Humble Bundle",
    "fanatical": "Fanatical",
    "prime gaming": "Prime Gaming",
    "amazon": "Prime Gaming",
    "gmg": "Green Man Gaming",
    "alienware": "Alienware",
    "playstation": "PlayStation",
    "nintendo": "Nintendo",
}
_SUFFIX = re.compile(r"\s*\((?P<store>[^()]*)\)\s*(?P<key>key\s+)?giveaway\s*$", re.IGNORECASE)


def _store(title: str, platforms: str) -> str:
    """The store the entry is from: the title says it, the platform list is the fallback."""
    match = _SUFFIX.search(title)
    if match:
        name = STORES.get(match.group("store").strip().lower())
        if name:
            return name
    for part in str(platforms or "").split(","):
        name = STORES.get(part.strip().lower())
        if name:
            return name
    return "Unknown store"


def _title(raw: str) -> str:
    stripped = _SUFFIX.sub("", str(raw or "")).strip()
    return stripped or str(raw or "").strip()


def _ends(raw: Any) -> tuple[Optional[str], Optional[str]]:
    """``(date, source words)`` from GamerPower's end date; ``None`` when it states none."""
    text = str(raw or "").strip()
    if not text or text.upper() == "N/A":
        return None, None
    date = text.split(" ")[0]
    return (date if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) else None), text


def _row_to_offer(row: dict[str, Any]) -> Optional[Offer]:
    title = str(row.get("title") or "").strip()
    link = str(row.get("open_giveaway_url") or row.get("open_giveaway") or "").strip()
    if not title or not link:
        return None
    if str(row.get("status") or "Active").strip().lower() not in ("active", ""):
        return None
    kind, reason = classify(
        f"{title} {row.get('description') or ''} {row.get('instructions') or ''}"
    )
    suffix = _SUFFIX.search(title)
    if suffix and suffix.group("key"):
        # A key handout that asks for an account task first is not a store giveaway.
        kind, reason = UNCLEAR, KEY_TASK
    ends_date, ends_text = _ends(row.get("end_date"))
    return Offer(
        store=_store(title, str(row.get("platforms") or "")),
        title=_title(title),
        kind=kind,
        reason=reason,
        claim_url=link,
        source="gamerpower",
        direct=False,
        ends_date=ends_date,
        ends_text=ends_text,
        worth=str(row.get("worth") or "").strip() or None,
    )


def _land(offer: Offer) -> Offer:
    """Follow the aggregator's redirect once, so the entry carries the store's own page."""
    final = resolve(offer.claim_url)
    if not final or "gamerpower.com" in final:
        return offer
    return Offer(
        store=offer.store,
        title=offer.title,
        kind=offer.kind,
        reason=offer.reason,
        claim_url=final,
        source=offer.source,
        direct=True,
        ends_at=offer.ends_at,
        ends_date=offer.ends_date,
        ends_text=offer.ends_text,
        worth=offer.worth,
    )


def offers() -> list[Offer]:
    """Every PC giveaway GamerPower lists right now, with the store's own link where it resolves."""
    payload = get_json(API, {"platform": "pc", "type": "game"})
    rows = [row for row in payload or [] if isinstance(row, dict)]
    found = [offer for offer in (_row_to_offer(row) for row in rows) if offer is not None]
    if not found:
        return []
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(_land, found))
