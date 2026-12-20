"""Free games that are his to keep, from the stores' own feeds.

``model`` holds one offer and how its kind was decided (keep, free weekend, trial, unclear);
``http`` is the one GET each feed gets; ``epic``, ``steam`` and ``gamerpower`` are the sources, each
responsible for its own store's answer; ``aggregate`` merges them, drops the duplicates two feeds
found and reports which feed is missing; ``render`` writes the digest a person reads; ``daily``
keeps one identity's "send it every morning" setting and delivers it from the housekeeping tick.

No model is involved anywhere: every value comes from a store's own API or page.
"""

from freegames.aggregate import Report, collect
from freegames.daily import DailyStore, due, parse_time, tick
from freegames.model import Discount, Offer, SourceResult
from freegames.render import render_report

__all__ = [
    "DailyStore",
    "Discount",
    "Offer",
    "Report",
    "SourceResult",
    "collect",
    "due",
    "parse_time",
    "render_report",
    "tick",
]
