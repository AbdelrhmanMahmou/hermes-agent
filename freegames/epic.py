"""Epic's own free-game feed: what is free now, when it ends, and the page that claims it.

Epic publishes the running promotion and its end moment on one static endpoint, so this store
needs no scraping: the entry carries an exact end time and the store page it is claimed from.
"""

from __future__ import annotations

from typing import Any, Optional

from freegames.http import get_json
from freegames.model import EPIC_FREE_GAME, KEEP, PRICE_ONLY, UNCLEAR, Offer, classify

API = "https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions"
PAGE = "https://store.epicgames.com/en-US/p/"


def _elements(payload: Any) -> list[dict[str, Any]]:
    store = (((payload or {}).get("data") or {}).get("Catalog") or {}).get("searchStore") or {}
    return [row for row in store.get("elements") or [] if isinstance(row, dict)]


def _slug(element: dict[str, Any]) -> str:
    """The store page's slug: a product slug, else the catalog mapping, else the promotion slug."""
    slug = str(element.get("productSlug") or "").strip()
    if slug and slug != "[]":
        return slug
    for mapping in (element.get("catalogNs") or {}).get("mappings") or []:
        page = str((mapping or {}).get("pageSlug") or "").strip()
        if page:
            return page
    slug = str(element.get("urlSlug") or "").strip()
    return "" if slug == "[]" else slug


def _end(promotions: Any) -> tuple[Optional[str], Optional[str]]:
    """The first end moment Epic states for the running promotion."""
    for group in promotions or []:
        for offer in (group or {}).get("promotionalOffers") or []:
            end = str((offer or {}).get("endDate") or "").strip()
            if end:
                return end, end
    return None, None


def _worth(total: dict[str, Any]) -> Optional[str]:
    original = total.get("originalPrice")
    currency = str(total.get("currencyCode") or "").strip()
    if not original or not currency:
        return None
    return f"{float(original) / 100:.2f} {currency}"


def offers() -> list[Offer]:
    """Every Epic giveaway running right now."""
    payload = get_json(API, {"locale": "en-US", "country": "US", "allowCountries": "US"})
    found: list[Offer] = []
    for element in _elements(payload):
        running = (element.get("promotions") or {}).get("promotionalOffers") or []
        if not running:
            continue  # announced but not started: not something he can claim today
        slug = _slug(element)
        if not slug:
            continue
        total = (element.get("price") or {}).get("totalPrice") or {}
        ends_at, ends_text = _end(running)
        if total.get("originalPrice") in (0, 0.0):
            # Epic's free-game promotion: the game is free because it is the giveaway, not because
            # it is discounted, and it stays in the library.
            kind, reason = KEEP, EPIC_FREE_GAME
        else:
            # A 100%-off promotion on a game that normally costs money: Epic promises the discount,
            # not the library, so it is not counted as keep-forever.
            kind, reason = classify(f"{element.get('title') or ''} {element.get('description') or ''}")
            if kind == KEEP:
                kind, reason = UNCLEAR, PRICE_ONLY
        found.append(
            Offer(
                store="Epic Games",
                title=str(element.get("title") or "").strip(),
                kind=kind,
                reason=reason,
                claim_url=f"{PAGE}{slug}",
                source="epic",
                ends_at=ends_at,
                ends_text=ends_text,
                worth=_worth(total),
            )
        )
    return found
