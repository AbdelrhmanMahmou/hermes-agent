"""The owner's own words, waiting to become memory.

A note is only ever made from a message the owner actually sent - that is the rule the
ingest layer is built on - so the one thing the live gateway has to do is keep the
owner's messages somewhere the pass can read them later, and keep everyone else's out.

Two properties matter more than speed here:

* **Owner only.** The gate is explicit (``remember_owner_turn``), because a guest's words
  becoming the owner's memory is the failure this whole layer is meant to avoid, and it
  would be silent.
* **Never in the way of a turn.** Appending a line is wrapped so a full disk or a broken
  permissions mask cannot fail the turn it happened in.

The file is a JSONL inbox under ``<home>/memories/.inbox.jsonl``. Nothing reads it during a
turn; the daily consolidation pass drains it, and re-reading a message that was already
recorded costs nothing because ingest skips a quote the note already carries.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

INBOX_FILE = ".inbox.jsonl"
# A turn's text longer than this is a paste, not something said about the owner.
_MAX_TEXT = 4000
_lock = threading.Lock()


def inbox_path(root: Path) -> Path:
    return Path(root) / INBOX_FILE


def remember(text: str, *, at: Optional[float] = None, root: Optional[Path] = None) -> bool:
    """Append one owner message to the inbox. Returns whether it was written; never raises."""
    clean = " ".join(str(text or "").split())
    if not clean or len(clean) > _MAX_TEXT:
        return False
    moment = float(at if at is not None else time.time())
    if root is None:
        try:
            from hermes_constants import get_hermes_home

            root = get_hermes_home() / "memories"
        except Exception as exc:
            logger.debug("memory inbox root unavailable: %s", exc, exc_info=True)
            return False
    try:
        path = inbox_path(Path(root))
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps({"text": clean, "at": moment}, ensure_ascii=False) + "\n"
        with _lock, path.open("a", encoding="utf-8") as handle:
            handle.write(line)
        return True
    except OSError as exc:
        logger.debug("memory inbox write skipped: %s", exc)
        return False


def remember_owner_turn(is_owner: bool, text: str, *, at: Optional[float] = None,
                        root: Optional[Path] = None) -> bool:
    """Record a turn's text only when the speaker is the owner.

    The gate is a named function rather than an ``if`` at the call site so the rule has one
    home: a group member's message is not the owner's memory, however it reached the bot.
    """
    if not is_owner:
        return False
    return remember(text, at=at, root=root)


_GROUP_CHAT_TYPES = frozenset({"group", "supergroup", "forum", "channel"})


def remember_authorized_turn(pairing_store, source, text: str, *, at: Optional[float] = None,
                             root: Optional[Path] = None) -> bool:
    """Record a message only when it is the owner's own: paired sender, direct conversation.

    This is the closest thing this version has to an owner predicate. A sender in the pairing
    store was approved individually by the operator, which is who the owner is on a
    single-user agent; a group member reaches the bot through a chat grant, not as the owner,
    so a group conversation is refused outright. An allowlist-only deployment therefore keeps
    no memory here: a missing note is recoverable, a guest's words in his memory are not.
    """
    platform = getattr(getattr(source, "platform", None), "value", "") or ""
    user_id = str(getattr(source, "user_id", "") or "")
    chat_type = str(getattr(source, "chat_type", "") or "").strip().lower()
    if not user_id or chat_type in _GROUP_CHAT_TYPES:
        return False
    approved = getattr(pairing_store, "is_approved", None)
    if not callable(approved):
        return False
    try:
        if not approved(platform, user_id):
            return False
    except Exception as exc:  # a pairing store that cannot answer is not an approval
        logger.debug("memory inbox approval check failed: %s", exc)
        return False
    return remember(text, at=at, root=root)


def drain(root: Path, *, limit: int = 2000, delete: bool = True) -> list[tuple[str, float]]:
    """Read the pending messages, oldest first; with *delete* the file is emptied as well.

    A caller that must not lose a message (the nightly pass, which writes notes from these)
    passes ``delete=False`` and calls :func:`clear` once the words are safely recorded. A line
    that does not parse is dropped rather than failing the pass: one bad byte must not stop
    memory from being kept.
    """
    path = inbox_path(Path(root))
    if not path.exists():
        return []
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        logger.debug("memory inbox unreadable: %s", exc)
        return []
    out: list[tuple[str, float]] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if not isinstance(item, dict):
            continue
        text = " ".join(str(item.get("text") or "").split())
        if not text:
            continue
        try:
            at = float(item.get("at") or 0)
        except (TypeError, ValueError):
            at = 0.0
        out.append((text, at))
    if delete:
        clear(root)
    return out[-limit:]


def clear(root: Path) -> bool:
    """Empty the inbox. Returns whether it is gone; a missing inbox is already clear."""
    path = inbox_path(Path(root))
    try:
        path.unlink()
    except FileNotFoundError:
        return True
    except OSError as exc:
        logger.debug("memory inbox could not be emptied: %s", exc)
        return False
    return True
