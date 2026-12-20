"""Free games, as the first declared source: the same feeds, the same keep-versus-weekend call.

The store feeds are unchanged - ``freegames.aggregate.collect`` still reads Epic, Steam and the long
tail and still decides keep, unclear, free weekend or trial. This module only says how a store's
offer becomes a brief item, and reuses the digest's own line and note writers, so an entry reads
exactly as it did when the free-games list was the whole message.
"""

from __future__ import annotations

from briefing.model import Item, RenderCtx, SourceFeed
from briefing.sources import SourceSpec, register
from freegames.aggregate import Report, collect
from freegames.model import KEEP, TRIAL, UNCLEAR, WEEKEND
from freegames.render import entry_text, report_notes

NAME = "free_games"
GROUP_KEEP, GROUP_UNCLEAR, GROUP_EXCLUDED = "keep", "unclear", "excluded"

GROUPS = {
    "keep": {
        "ar": "✅ تفضل في مكتبتك",
        "en": "✅ Yours to keep",
    },
    "unclear": {
        "ar": "❓ مش مؤكد إنها تفضل لك",
        "en": "❓ Not confirmed as yours to keep",
    },
    "excluded": {
        "ar": "🚫 فري ويكند أو تجربة - مش للاحتفاظ",
        "en": "🚫 Free weekend or trial - not yours to keep",
    },
}
LABEL = {"ar": "🎮 ألعاب مجانية", "en": "🎮 Free games"}

# A giveaway is the thing he asked for, so it is always worth its place; an unconfirmed one is worth
# a mention while it is new; a free weekend is not what he asked for at all.
_WEIGHT = {KEEP: 1.0, UNCLEAR: 0.55, WEEKEND: 0.1, TRIAL: 0.1}
_GROUP = {KEEP: GROUP_KEEP, UNCLEAR: GROUP_UNCLEAR, WEEKEND: GROUP_EXCLUDED, TRIAL: GROUP_EXCLUDED}

DROPPED = {
    "unclear": {
        "ar": "و{n} عنصر تاني المصدر مش أكد إنها تفضل لك (فوق أهم {shown} بس)",
        "en": "and {n} more the source does not confirm as yours to keep (only the top {shown} above)",
    },
}


def _item(offer) -> Item:
    return Item(
        source=NAME,
        key=f"{offer.store}:{offer.title}".lower(),
        title=offer.title,
        url=offer.claim_url,
        group=_GROUP.get(offer.kind, GROUP_UNCLEAR),
        weight=_WEIGHT.get(offer.kind, 0.4),
        tags=(offer.store,),
        ends_at=offer.ends_at,
        ends_date=offer.ends_date,
        payload=offer,
    )


def fetch() -> SourceFeed:
    """Every store's answer today, as items; the report itself rides along for the notes."""
    report: Report = collect()
    return SourceFeed(items=tuple(_item(offer) for offer in report.offers), extra=report)


def render_line(item: Item, ctx: RenderCtx) -> str:
    """One offer, in the digest's own wording: store, value, last day, the store's claim page."""
    return entry_text(item.payload, ctx.local, ctx.language)


def render_notes(feed: SourceFeed, ctx: RenderCtx) -> tuple[str, ...]:
    """Discounts, feeds that did not answer, stores with nothing - straight from the digest."""
    if not isinstance(feed.extra, Report):
        return ()
    return report_notes(feed.extra, ctx.language)


def render_dropped(group: str, count: int, ctx: RenderCtx) -> str | None:
    template = (DROPPED.get(group) or {}).get(ctx.language)
    if not template or count <= 0:
        return None
    return template.format(n=count, shown=SPEC.cap_for(group) if SPEC else 0)


SPEC = register(
    SourceSpec(
        name=NAME,
        label=LABEL,
        fetch=fetch,
        render_line=render_line,
        groups=GROUPS,
        render_notes=render_notes,
        render_dropped=render_dropped,
        floor=0.5,
        group_cap={GROUP_KEEP: 5, GROUP_UNCLEAR: 3, GROUP_EXCLUDED: 2},
        order=10,
    )
)
