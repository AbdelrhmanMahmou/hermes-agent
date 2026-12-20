"""Durable context for a reply decision: retrieved by meaning, not stuffed into every prompt.

The reply decision used to see only the last few turns of this chat, so "send me the work sheet"
could not resolve to the folder it names. This module assembles the parts that do not change per
turn from sources that already exist - the memory notes and their vector index, the project's
own documentation folder - and caches them, so a decision costs a local search and no provider call.
"""

import logging
import os
import re
import time
from pathlib import Path
from typing import Optional

from hermes_constants import get_hermes_home

logger = logging.getLogger(__name__)

_CACHE_TTL_S = 300.0
_cache: dict[tuple, tuple[float, object]] = {}


def memory_root() -> Optional[Path]:
    """The profile's memory root, when the gateway knows one."""
    raw = os.environ.get("HERMES_MEMORY_DIR") or os.environ.get("HERMES_MEMORY_ROOT")  # health: allow HX002 -- a test/second-set override; the real location is the profile's
    if raw:
        root = Path(raw).expanduser()
        return root if root.is_dir() else None
    default = get_hermes_home() / "memory"
    return default if default.is_dir() else None


def _cached(key: tuple, build):
    now = time.time()
    hit = _cache.get(key)
    if hit and now - hit[0] < _CACHE_TTL_S:
        return hit[1]
    value = build()
    _cache[key] = (now, value)
    return value


def clear_cache() -> None:
    _cache.clear()


def recall_memory(query: str, *, root: Optional[Path] = None, limit: int = 4,
                  sharing=None, viewer_id: str = "", group_id: Optional[str] = None,
                  viewer_is_owner: bool = False, audit=None) -> list[str]:
    """The few memory notes closest to what he just said, as one-line reminders.

    A note is private until the owner shares it. The owner's own read is never filtered - they are
    his notes; anyone else's read is filtered note by note against his grants, and a note nobody
    shared is dropped exactly as if it had never been written.
    """
    root = root or memory_root()
    if root is None or not (query or "").strip():
        return []
    try:
        from gateway import memory_vectors
        hits = memory_vectors.search(root, query, limit=limit)
    except Exception:  # an unreadable index is an empty recall, not a failed turn
        logger.warning("reply context: the memory index could not be searched", exc_info=True)
        return []
    lines = []
    for note in hits:
        note_id = str(getattr(note, "id", "") or "")
        if sharing is not None and note_id and not viewer_is_owner:
            from gateway.sharing import NOTE, PRIVATE, may_disclose
            rule = sharing.rule_for(note_id, NOTE)
            allowed = may_disclose(rule, viewer_id, group_id=group_id)
            if audit is not None and rule.scope != PRIVATE:
                # only what was actually shared is worth a line: who read it, and who did not
                audit.record("read", kind=NOTE, item=note_id, viewer=viewer_id,
                             group=group_id or "", outcome="shown" if allowed else "hidden")
            if not allowed:
                continue  # private unless the owner shared it: looks like it was never there
        title = getattr(note, "title", None) or getattr(note, "id", "")
        body = re.sub(r"\s+", " ", str(getattr(note, "body", "") or ""))[:220]
        lines.append(f"- {note_id} · {title}: {body}".rstrip())
    return lines


def project_record(root: Optional[Path], *, limit: int = 24) -> list[str]:
    """The project's own documentation folder, by name, so a reference to it resolves."""
    if root is None:
        return []
    folder = Path(root) / "comments"
    if not folder.is_dir():
        return []

    def build() -> list[str]:
        entries = sorted(folder.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
        lines = []
        for path in entries[:limit]:
            try:
                first = ""
                for line in path.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        first = line.strip().lstrip("# ").strip()
                        break
            except OSError:
                first = ""
            lines.append(f"- {path.name}: {first[:120]}".rstrip(": "))
        return lines

    stamp = max((p.stat().st_mtime for p in folder.glob("*.md")), default=0.0)
    return _cached(("project_record", str(folder), stamp), build)


def assemble(*, query: str, turns: list[dict], busy: Optional[str] = None,
             memory: Optional[Path] = None, project: Optional[Path] = None,
             sharing=None, viewer_id: str = "", group_id: Optional[str] = None,
             viewer_is_owner: bool = False, audit=None) -> str:
    """The decision's context: recent turns for tone, retrieved durable facts for meaning."""
    parts: list[str] = []
    record = project_record(project)
    if record:
        parts.append("The project's documentation folder (comments/) holds, newest first:\n"
                     + "\n".join(record))
    remembered = (recall_memory(query, root=memory, sharing=sharing,
                                viewer_id=viewer_id, group_id=group_id,
                                viewer_is_owner=viewer_is_owner, audit=audit)
                  if memory is not None else [])
    if remembered:
        parts.append("From memory, closest to what he just said:\n" + "\n".join(remembered))
    if busy:
        parts.append(f"The assistant is in the middle of: {busy}")
    recent = []
    for turn in (turns or [])[-6:]:
        who = "user" if turn.get("role") == "user" else "assistant"
        recent.append(f"{who} [{turn.get('form') or 'text'}]: {(turn.get('text') or '').strip()[:400]}")
    if recent:
        parts.append("Recent turns, for register:\n" + "\n".join(recent))
    return "\n\n".join(parts)
