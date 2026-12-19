"""Gateway housekeeping chore for the structured memory files.

The memory files are written incrementally - one note at a time, from one conversation at a
time - so the repairs in :mod:`gateway.memory_consolidate` are what keep them readable:
a note with no start date, a supersede that crashed between its two writes, the same fact
saved twice. None of that is urgent, and all of it is invisible to whoever asks a question
next, so it runs from the housekeeping thread instead of in a turn.

The tick is hourly and the pass itself is gated to once a day by its own stamp, so a
gateway restart does not re-run it and a long-lived gateway does not skip it.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def consolidate_memory_files() -> None:
    """Repair, dedupe and re-index one profile's memory files, at most once a day."""
    from gateway.memory_consolidate import run_if_due
    from hermes_constants import get_hermes_home

    # Structured notes sit beside the flat store: <home>/memories/{MEMORY.md,USER.md,entities/...}
    report = run_if_due(get_hermes_home() / "memories")
    if not report:
        return
    if report["backfilled"] or report["closed"] or report["duplicates"]:
        logger.info(
            "Memory files consolidated: %d notes, %d dated, %d closed, %d duplicates",
            report["notes"], len(report["backfilled"]), len(report["closed"]),
            len(report["duplicates"]))
