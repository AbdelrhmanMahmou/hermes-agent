"""The framework on the turn's path: which rule owns this change, before any code is written.

Everything this module does is decided in ``architecture``; what lives here is the plumbing of a
gateway turn. The router runs off the event loop because it shells out to the vendored CLI, and what
comes back is a note that rides the current user message - the owning skill's brief and the check
that will judge the change.

A failure here is silence. A router that could not read a change must never be the reason a message
went unanswered, so every path out of ``route_turn`` that is not a note returns None and the turn
runs exactly as it would have.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

logger = logging.getLogger("gateway.run")


async def route_turn(event: Any) -> Optional[str]:
    """The note for this turn, or None when there is nothing to route or nothing to route with."""
    if getattr(event, "internal", False):
        return None  # a system or plugin turn is not somebody asking for a change
    text = getattr(event, "text", "") or ""
    if not text.strip():
        return None
    try:
        from architecture.turn import note_for_message
    except Exception:  # a profile without the package still answers its messages
        logger.debug("architecture: not importable", exc_info=True)
        return None
    try:
        return await asyncio.to_thread(note_for_message, text)
    except Exception:  # health: allow BLE001 -- reading a change must never stop it being made
        logger.warning("architecture: routing failed; the turn runs as it would have", exc_info=True)
        return None
