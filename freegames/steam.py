"""Steam's own store search and app pages.

Steam has no giveaway API. What it does expose is the store search, which can be asked for
100%-off specials, and each app page states the promotion in its own words: "Free to keep when you
get it before Dec 20" is the keep-forever case, "Free Weekend" is not. The page is read because the
search result alone does not say which of the two it is.
"""

from __future__ import annotations

import html
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from freegames.http import SourceError, get_json, get_text
from freegames.model import (
    KEEP,
    PRICE_ONLY,
    STEAM_FREE_TO_KEEP,
    UNCLEAR,
    Discount,
    Offer,
    classify,
)

SEARCH = "https://store.steampowered.com/search/results/"
APP = "https://store.steampowered.com/app/{appid}/"
SPECIALS = "https://store.steampowered.com/api/featuredcategories"

_APP_ANCHOR = '<a href="https://store.steampowered.com/app/'
_TITLE = re.compile(r'<span class="title">(?P<title>.*?)</span>', re.DOTALL)
_DISCOUNT = re.compile(r'data-discount="(?P<discount>\d+)"')
_NOTICE = re.compile(r'<p class="game_purchase_discount_quantity[^"]*"[^>]*>(?P<notice>.*?)</p>', re.DOTALL)
_TAGS = re.compile(r"<[^>]+>")
_END = re.compile(
    r"before (?P<month>[A-Z][a-z]{2}) (?P<day>\d{1,2})(?: @ (?P<time>\d{1,2}:\d{2}\s*[ap]m))?", re.IGNORECASE
)
MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAGS.sub(" ", text))).strip()


def _free_apps() -> list[tuple[str, str]]:
    """Apps the store lists as 100% off right now, as ``(appid, title)``."""
    payload = get_json(
        SEARCH,
        {
            "query": "",
            "start": 0,
            "count": 100,
            "maxprice": "free",
            "specials": 1,
            "infinite": 1,
            "category1": 998,  # games, so a free DLC pack is not listed as a game
            "cc": "US",
            "l": "english",
        },
    )
    listing = str((payload or {}).get("results_html") or "")
    if not listing:
        raise SourceError("the store search returned no list")
    apps: list[tuple[str, str]] = []
    for block in listing.split(_APP_ANCHOR)[1:]:
        appid = re.match(r"(\d+)", block)
        discount = _DISCOUNT.search(block)
        title = _TITLE.search(block)
        if not (appid and discount and title):
            continue
        if int(discount.group("discount")) != 100:
            continue
        apps.append((appid.group(1), _clean(title.group("title"))))
    return apps


def _notice(appid: str) -> str:
    """The purchase notice on the app page - where Steam says what kind of free this is."""
    try:
        page = get_text(APP.format(appid=appid), {"cc": "US", "l": "english"})
    except SourceError:
        return ""
    match = _NOTICE.search(page)
    return _clean(match.group("notice")) if match else ""


def _day_from(notice: str, today: datetime) -> str | None:
    """The day the promotion ends, read from Steam's own sentence; None when it states none."""
    match = _END.search(notice)
    if not match:
        return None
    month = MONTHS.get(match.group("month").lower()[:3])
    if not month:
        return None
    day = int(match.group("day"))
    year = today.year
    try:
        moment = datetime(year, month, day, tzinfo=UTC)
    except ValueError:
        return None
    if moment.date() < today.date() - timedelta(days=1):
        try:
            moment = datetime(year + 1, month, day, tzinfo=UTC)
        except ValueError:
            return None
    return moment.date().isoformat()


def offers() -> list[Offer]:
    """Steam's free-to-keep promotions, each read from its own app page."""
    today = datetime.now(UTC)
    found: list[Offer] = []
    for appid, title in _free_apps():
        notice = _notice(appid)
        if not notice:
            found.append(
                Offer(
                    store="Steam",
                    title=title,
                    kind=UNCLEAR,
                    reason=PRICE_ONLY,
                    claim_url=APP.format(appid=appid),
                    source="steam",
                )
            )
            continue
        kind, reason = classify(notice)
        if kind == KEEP:
            reason = STEAM_FREE_TO_KEEP
        found.append(
            Offer(
                store="Steam",
                title=title,
                kind=kind,
                reason=reason,
                claim_url=APP.format(appid=appid),
                source="steam",
                ends_date=_day_from(notice, today),
                ends_text=notice,
            )
        )
    return found


def discounts(minimum: int = 70, limit: int = 6) -> list[Discount]:
    """The deepest current Steam specials - secondary to the giveaways, and kept apart from them."""
    payload: Any = get_json(SPECIALS, {"cc": "US", "l": "english"})
    items = ((payload or {}).get("specials") or {}).get("items") or []
    rows: list[Discount] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        percent = int(item.get("discount_percent") or 0)
        if percent < minimum:
            continue
        final = item.get("final_price")
        currency = str(item.get("currency") or "").strip()
        rows.append(
            Discount(
                store="Steam",
                title=str(item.get("name") or "").strip(),
                percent=percent,
                url=APP.format(appid=item.get("id")),
                price=(f"{float(final) / 100:.2f} {currency}" if final and currency else None),
            )
        )
    rows.sort(key=lambda row: (-row.percent, row.title.lower()))
    return rows[:limit]
