"""What he wrote back after the brief - the one engagement signal a chat bot really gets.

There is no read receipt and no click tracking here: a brief that was opened and ignored and one
that was never opened look exactly the same. A reply does not. This reads the person's own messages
in the chat the brief went to, after the moment it was sent, so the next brief can tell what he
picked up on. When the store cannot be read, it says so by returning nothing - never by guessing.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)

MAX_ROWS = 60


def _text(content) -> str:
    """A stored message body as plain text, whether it is one string or content blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") in (None, "text"):
                parts.append(str(block.get("text") or ""))
            elif isinstance(block, str):
                parts.append(block)
        return "\n".join(part for part in parts if part)
    return ""


def replies_after(session_id: str, after: datetime, *, limit: int = MAX_ROWS) -> Optional[list[str]]:
    """His own messages in that chat after ``after``; ``None`` when the transcript cannot be read."""
    if not str(session_id or "").strip():
        return None
    try:
        from hermes_constants import get_hermes_home
        from persistence.conversation.messages import TranscriptRead
        from persistence_assembly import open_persistence_reader

        with open_persistence_reader(get_hermes_home()) as reader:
            reader.ready()
            rows = reader.messages.read_transcript(
                session_id, TranscriptRead(latest=True, limit=limit)
            )
    except Exception:  # no store, no schema, a worker's RPC store: no signal, said out loud in the log
        logger.info("brief: cannot read the chat transcript for %s", session_id, exc_info=True)
        return None
    moment = after.timestamp()
    return [
        text
        for row in rows
        if getattr(row, "role", "") == "user" and float(getattr(row, "timestamp", 0) or 0) > moment
        for text in [_text(row.content)]
        if text.strip()
    ]
