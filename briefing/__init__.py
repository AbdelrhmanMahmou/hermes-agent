"""The daily brief: declared sources in, what is worth his attention out, at his own moment.

``model`` holds one item, one source's answer and one person's brief; ``sources`` is the table of
declared sources, so a new one is a declaration rather than a feature; ``source_freegames`` and
``source_rss`` are the two that exist; ``filter`` decides what earns a place and what does not;
``judge`` is the one place a cheap model may settle a borderline call; ``interest`` is what he
acted on and what he passed over; ``schedule`` is his hour or his window, with no default hour;
``store`` is his own settings file; ``render`` is the message he reads; ``transcript`` reads his
replies; ``engine`` builds and delivers it from the gateway's tick.

No model is involved unless a source declares that a rule cannot settle its items.
"""

from briefing.engine import build, tick, tick_safely
from briefing.filter import Selection, select
from briefing.model import Item, RenderCtx, SourceFeed
from briefing.render import render_brief
from briefing.schedule import describe, due, make, target
from briefing.sources import SourceSpec, declared, get, register

__all__ = [
    "Item",
    "RenderCtx",
    "Selection",
    "SourceFeed",
    "SourceSpec",
    "build",
    "declared",
    "describe",
    "due",
    "get",
    "make",
    "register",
    "render_brief",
    "select",
    "target",
    "tick",
    "tick_safely",
]
