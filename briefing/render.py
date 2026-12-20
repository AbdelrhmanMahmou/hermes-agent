"""The message he reads: each source's part, the entries that earned a place, and nothing else.

The free-games part keeps the digest's own lines and groups, so an offer still reads exactly as it
did when that list was the whole message. A morning with nothing worth sending says so in one line
and then names what was checked, which is more useful than a padded list and shorter to read.
"""

from __future__ import annotations

from datetime import datetime
from typing import Iterable

from briefing.filter import Selection
from briefing.model import RenderCtx, zone
from briefing.sources import get as source_for
from freegames.render import MONTHS, WEEKDAYS

WORDS = {
    "ar": {
        "heading": "☀️ بريف النهاردة",
        "quiet": "مفيش حاجة تستاهل انتباهك النهاردة.",
        "checked": "اتفحص",
        "failed": "مصدر مش راجع",
    },
    "en": {
        "heading": "☀️ Today's brief",
        "quiet": "Nothing worth your attention today.",
        "checked": "checked",
        "failed": "source did not answer",
    },
}


def _heading(ctx: RenderCtx) -> str:
    words = WORDS[ctx.language]
    local = ctx.local
    return (
        f"{words['heading']} — {WEEKDAYS[ctx.language][local.weekday()]} "
        f"{local.day} {MONTHS[ctx.language][local.month - 1]}"
    )


def _section(selection_item, ctx: RenderCtx) -> str:
    spec = source_for(selection_item.source)
    if spec is None:
        return ""
    blocks = [f"{spec.label_for(ctx.language)} ({len(selection_item.items)})"]
    declared_groups = spec.group_order()
    present = {item.group for item in selection_item.items}
    groups = [group for group in declared_groups if group in present]
    groups += sorted(present - set(declared_groups))
    for group in groups:
        heading = spec.group_heading(group, ctx.language)
        if heading:
            blocks.append(heading)
        blocks.extend(spec.render_line(item, ctx) for item in selection_item.items if item.group == group)
    dropped = selection_item.dropped or {}
    for group, count in dropped.items():
        note = spec.render_dropped(group, count, ctx) if spec.render_dropped else None
        if note:
            blocks.append(note)
    if spec.render_notes:
        blocks.extend(spec.render_notes(selection_item.feed, ctx))
    return "\n".join(blocks)


def _speaks_for_itself(section) -> bool:
    spec = source_for(section.source)
    return bool(spec and spec.render_notes)


MAX_REASON = 80


def _checked_line(checked: Iterable[tuple[str, int, str]], ctx: RenderCtx) -> str:
    words = WORDS[ctx.language]
    parts = []
    for name, count, error in checked:
        if not error:
            parts.append(f"{name} {count}")
            continue
        reason = error if len(error) <= MAX_REASON else f"{error[:MAX_REASON - 1]}…"
        parts.append(f"{name}: {reason or words['failed']}")
    return f"{words['checked']}: " + " · ".join(parts) if parts else ""


def render_brief(
    selection: Selection,
    *,
    language: str = "ar",
    zone_name: str = "Africa/Cairo",
    now: datetime,
    checked: Iterable[tuple[str, int, str]] = (),
) -> str:
    """The whole brief as one message, in Arabic or English."""
    language = "en" if str(language).lower().startswith("en") else "ar"
    ctx = RenderCtx(language=language, zone_name=zone_name, now=now)
    blocks = [_heading(ctx)]
    if not selection.items:
        blocks.append(WORDS[language]["quiet"])
    blocks.extend(block for block in (_section(section, ctx) for section in selection.sections) if block)
    line = _checked_line(checked, ctx)
    # One source that says what it read itself needs no second account of it; several sources do.
    if line and (len(selection.sections) != 1 or not _speaks_for_itself(selection.sections[0])):
        blocks.append(line)
    return "\n\n".join(blocks)


def local_moment(now: datetime, zone_name: str) -> datetime:
    """The moment in the person's zone, for anything that needs the local day."""
    return now.astimezone(zone(zone_name))
