"""What was shared with whom, and what was read - in a file he can read, and in chat.

Sharing is a permission he hands out, so he should be able to see the history of it without
reading code: one append-only line per grant, per revocation, and per read of something that was
actually shared. Private-by-default notes nobody shared are not logged - there is nothing to
account for - so the log stays a record of his decisions, not of every glance at his own memory.
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

FILE_NAME = "share-audit.jsonl"
MAX_TAIL = 200


class ShareAudit:
    """One owner's sharing history, as JSON lines beside his own space."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def record(self, action: str, *, kind: str = "", item: str = "", audience: str = "",
               actor: str = "", viewer: str = "", group: str = "", outcome: str = "") -> None:
        entry = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "action": action, "kind": kind,
                 "item": item, "audience": audience, "actor": actor, "viewer": viewer,
                 "group": group, "outcome": outcome}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            logger.debug("could not append to the share audit", exc_info=True)

    def tail(self, limit: int = 20) -> list[dict]:
        limit = max(1, min(int(limit or 20), MAX_TAIL))
        try:
            rows = self.path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        for row in rows[-limit:]:
            try:
                entry = json.loads(row)
            except ValueError:
                continue
            if isinstance(entry, dict):
                out.append(entry)
        return out

    def render(self, limit: int = 20) -> str:
        """The last entries as plain Arabic lines: what, with whom, when, and who read it."""
        entries = self.tail(limit)
        if not entries:
            return "مفيش حاجة في السجل لسه."
        lines = []
        for entry in entries:
            lines.append(_line(entry))
        return "\n".join(lines)


_KIND_LABELS = {"note": "نوتة", "file": "ملف", "folder": "فولدر", "tool": "أداة", "": "حاجة"}
_AUDIENCE_LABELS = {"anyone": "أي حد", "people": "ناس بالاسم", "group": "جروب", "private": "خاصة"}


def _who(entry: dict) -> str:
    who = str(entry.get("viewer") or entry.get("actor") or "")
    group = str(entry.get("group") or "")
    return f"{who} جوّه {group}" if group else (who or "حد")


def _line(entry: dict) -> str:
    when = str(entry.get("at") or "").replace("T", " ")
    kind = _KIND_LABELS.get(str(entry.get("kind") or ""), "حاجة")
    item = str(entry.get("item") or "")
    action = str(entry.get("action") or "")
    if action == "share":
        audience = _AUDIENCE_LABELS.get(str(entry.get("audience") or ""), "حد")
        return f"{when} — شاركت {kind} «{item}» مع {audience}."
    if action == "revoke":
        return f"{when} — سحبت {kind} «{item}» ورجّعتها خاصة."
    if action == "read":
        outcome = "شافها" if str(entry.get("outcome") or "") == "shown" else "ما شفهاش"
        return f"{when} — {_who(entry)} {outcome} ({kind} «{item}»)."
    return f"{when} — {action} {kind} «{item}»."
