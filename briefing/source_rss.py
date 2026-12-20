"""A headline feed, as the second declared source - and the proof a source is a declaration.

Nothing here knows what the feed is about. It reads any RSS 2.0 or Atom document, keeps the newest
entries, and hands them over as items weighted by how fresh they are; a new feed is one ``register``
line at the bottom of this file, with no new tool, setting, filter or schedule.
"""

from __future__ import annotations

import logging
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Optional

from briefing.model import Item, RenderCtx, SourceFeed
from briefing.sources import SourceSpec, register

try:  # hardened parser wherever defusedxml is installed (every Hermes environment)
    from defusedxml.ElementTree import fromstring as _xml_fromstring
except ImportError:  # pragma: no cover - a Python without the optional hardening
    from xml.etree.ElementTree import fromstring as _xml_fromstring

logger = logging.getLogger(__name__)

MAX_ENTRIES = 25
TIMEOUT = 12
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; HermesBrief/1.0)"}
FRESH, TODAY, OLD = 0.85, 0.6, 0.3
_ATOM = "{http://www.w3.org/2005/Atom}"


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _moment(raw: str) -> Optional[datetime]:
    """When an entry was published, from either feed dialect; None when it cannot be read."""
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        moment = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        try:
            moment = datetime.fromisoformat(text)
        except ValueError:
            return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _weight(published: Optional[datetime], now: datetime) -> float:
    if published is None:
        return TODAY
    age = now - published
    if age <= timedelta(hours=6):
        return FRESH
    return TODAY if age <= timedelta(days=1) else OLD


def _child(entry, *names: str):
    """The first of these child elements the entry has, in either feed dialect."""
    for name in names:
        found = entry.find(name)
        if found is not None:
            return found
    return None


def _link(entry) -> str:
    """An entry's link: RSS puts it in the element's text, Atom in its href attribute."""
    node = _child(entry, "link", f"{_ATOM}link")
    if node is None:
        return ""
    return _text(node) or str(node.get("href") or "").strip()


def parse(document: str, *, source: str, now: Optional[datetime] = None) -> tuple[Item, ...]:
    """The entries in one feed document, newest first, weighted by how fresh they are."""
    moment = now or datetime.now(UTC)
    try:
        root = _xml_fromstring(document)  # noqa: S314 -- defusedxml when installed; stdlib only without it
    except (ValueError, SyntaxError) as err:  # defusedxml refuses, or the parser rejects the document
        raise ValueError(f"not a feed: {err}") from err
    entries = list(root.iter("item")) or list(root.iter(f"{_ATOM}entry"))
    items: list[Item] = []
    for entry in entries:
        link = _link(entry)
        title = _text(_child(entry, "title", f"{_ATOM}title"))
        if not title or not link:
            continue
        published = _moment(_text(_child(entry, "pubDate", f"{_ATOM}published", f"{_ATOM}updated")))
        items.append(
            Item(
                source=source,
                key=link,
                title=title,
                url=link,
                weight=_weight(published, moment),
                tags=(source,),
            )
        )
    items.sort(key=lambda item: item.weight, reverse=True)
    return tuple(items[:MAX_ENTRIES])


def read(url: str, *, source: str, now: Optional[datetime] = None) -> SourceFeed:
    """One GET, parsed; a feed that does not answer is named instead of taking the brief down."""
    request = urllib.request.Request(url, headers=dict(HEADERS))
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            document = response.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        logger.info("brief: feed %s did not answer (%s)", source, err)
        return SourceFeed(items=(), error=f"{type(err).__name__}: {err}")
    try:
        return SourceFeed(items=parse(document, source=source, now=now))
    except ValueError as err:
        return SourceFeed(items=(), error=str(err))


def render_line(item: Item, ctx: RenderCtx) -> str:
    """A headline and its link: the item's own words, nothing added."""
    return f"• {item.title}\n  {item.url}"


def render_notes(feed: SourceFeed, ctx: RenderCtx) -> tuple[str, ...]:
    if feed.ok:
        return ()
    label = "المصدر مش راجع" if ctx.language == "ar" else "the feed did not answer"
    return (f"⚠️ {label}: {feed.error}",)


# --- The declarations: one line per feed, and that is the whole cost of a second source ---------

HN = "https://hnrss.org/frontpage"
EGYPT_JOBS = "https://wuzzuf.net/rss/jobs?filters%5Bcountry%5D%5B0%5D=Egypt"

register(
    SourceSpec(
        name="hn",
        label={"ar": "📰 هاكر نيوز", "en": "📰 Hacker News"},
        fetch=lambda: read(HN, source="hn"),
        render_line=render_line,
        render_notes=render_notes,
        floor=0.5,
        default_cap=4,
        judge=True,  # headlines need judgement no keyword list can make
        order=40,
    )
)
register(
    SourceSpec(
        name="jobs",
        label={"ar": "💼 وظايف", "en": "💼 Jobs"},
        fetch=lambda: read(EGYPT_JOBS, source="jobs"),
        render_line=render_line,
        render_notes=render_notes,
        floor=0.5,
        default_cap=4,
        order=30,
    )
)
