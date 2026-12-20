"""One message in, one note out: the routing decision a turn makes before any code is written.

This is the whole default path, and it is deliberately boring: read the message for the shape of a
code change, ask the framework which skill owns it, hand back the note that carries the rule and
the check. No model is asked anything, and a failure at any step is silence - the turn runs exactly
as it would have without this module.
"""

from __future__ import annotations

import logging

logger = logging.getLogger("architecture.turn")


def note_for_message(text: str) -> str | None:
    """The note for this message, or None when it is not a code change or nothing could be read."""
    try:
        from architecture import note, route, task
    except Exception:  # a profile without the package still answers its messages
        logger.debug("architecture: not importable", exc_info=True)
        return None
    try:
        if not task.is_code_change(text):
            return None
        owner = route.owner_for(text)
        if owner is None:
            return None
        return note.build(owner, text)
    except (
        Exception
    ):  # health: allow BLE001 -- reading a change must never stop it being made
        logger.warning(
            "architecture: routing failed; the turn runs as it would have",
            exc_info=True,
        )
        return None
