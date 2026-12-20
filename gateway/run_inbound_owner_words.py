"""The owner's own words, kept for the nightly memory pass - and only his.

Gated in gateway/memory_inbox.py on the pairing store and on a direct chat: a group member's
message reaching the bot is not the owner's memory, and that mistake would be silent. An internal
event (a background-process notice, a heartbeat) is the system talking, not him, so it is skipped
here rather than at the call site.
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


def remember_owner_words(runner: Any, event: Any, source: Any, *, is_internal: bool = False) -> None:
    """Record one authorised turn's words. Never fails the turn it happens in."""
    if is_internal:
        return
    from gateway.memory_inbox import remember_authorized_turn

    try:
        store = runner._pairing_store_for(source)
    except Exception:  # no pairing store (a test, a CLI): the words are remembered without one
        logger.debug("inbound: no pairing store for the owner's words", exc_info=True)
        store = None
    remember_authorized_turn(store, source, getattr(event, "text", ""))
