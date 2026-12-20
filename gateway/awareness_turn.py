"""The awareness layer on the turn's path: one question that ends it, or one note that rides it.

Everything this module does is decided in ``awareness``; what lives here is the plumbing of a
gateway turn. The reading runs off the event loop (it reads a file, and on an ambiguous message it
may make one cheap model call), and what comes back is either

* a question to send instead of running a turn - the message was understood and one piece of it is
  his alone, so nothing is spent on a model deciding what to do with it, and
* a note staged as a sidecar, which rides the current user message and never the stored transcript:
  the turn reads what "it" means, and the record keeps what he actually typed.

A failure here is silence. A layer that could not read a message must never be the reason a message
went unanswered.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

logger = logging.getLogger("gateway.run")


async def read_turn(event: Any, source: Any, history: Any) -> Optional[Any]:
    """Read this message for this speaker; None when there is nothing to say or nothing to read with."""
    if getattr(event, "internal", False):
        return None  # a system or plugin turn is not somebody talking
    try:
        from awareness.engine import before_turn
    except Exception:  # a profile without the package still answers its messages
        logger.debug("awareness: not importable", exc_info=True)
        return None
    try:
        return await asyncio.to_thread(before_turn, event, source, history)
    except Exception:  # health: allow BLE001 -- reading a message must never stop it being answered
        logger.warning("awareness: reading the message failed; the turn runs as it would have",
                       exc_info=True)
        return None
