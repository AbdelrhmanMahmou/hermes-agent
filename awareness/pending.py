"""The question the layer asked, kept until he answers it - in his own space, and only his.

Asking a question and forgetting it is how a person ends up repeating themselves. So the question
is written down where his other settings live (his own ``utility`` folder, the same place his
reminders are), with the intent it was asked about and the moment it was asked. When he answers,
the answer completes that intent instead of starting a new reading from nothing; when he changes
the subject instead, the question is dropped rather than swallowing his next message.

It expires. A question asked yesterday about a list he has since forgotten is not an open question
any more, and a stale one would turn an ordinary message into the answer to something old.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Optional

FILE_NAME = "awareness.json"
VERSION = 1
TTL = timedelta(hours=8)


@dataclass(frozen=True, slots=True)
class Pending:
    """One question, the intent behind it, and when it was asked."""

    intent: Any  # awareness.model.Intent
    question: str
    missing: str
    language: str
    asked_at: datetime
    route: dict[str, Any]

    def fresh(self, now: datetime) -> bool:
        return now - self.asked_at <= TTL


def _path(scope) -> Path:
    """Where the open question lives: the speaker's own utility folder, or an explicit override.

    ``AWARENESS_PENDING_DIR`` exists so a caller that owns its state (a test, or a second
    conversation store) does not write into the profile's live file.
    """
    override = os.environ.get("AWARENESS_PENDING_DIR")
    if override:
        return Path(override) / FILE_NAME
    return Path(scope.guard("utility")) / FILE_NAME


def _intent_json(intent) -> dict[str, Any]:
    return {
        "capability": intent.capability,
        "action": intent.action,
        "slots": dict(intent.slots),
        "missing": list(intent.missing),
        "filled": [list(pair) for pair in intent.filled],
    }


def _intent_from(payload: dict[str, Any]):
    from awareness.model import Intent

    return Intent(
        capability=str(payload.get("capability") or ""),
        action=str(payload.get("action") or ""),
        slots=dict(payload.get("slots") or {}),
        missing=tuple(str(item) for item in payload.get("missing") or ()),
        filled=tuple((str(pair[0]), str(pair[1])) for pair in payload.get("filled") or () if len(pair) == 2),
    )


def load(scope, *, now: Optional[datetime] = None) -> Optional[Pending]:
    """The open question for this person, or None when there is none (or it has gone stale)."""
    try:
        raw = json.loads(_path(scope).read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError):
        return None
    if not isinstance(raw, dict) or not isinstance(raw.get("question"), dict):
        return None
    entry = raw["question"]
    try:
        asked_at = datetime.fromisoformat(str(entry.get("asked_at") or ""))
    except ValueError:
        return None
    if asked_at.tzinfo is None:
        asked_at = asked_at.replace(tzinfo=UTC)
    pending = Pending(
        intent=_intent_from(entry.get("intent") or {}),
        question=str(entry.get("text") or ""),
        missing=str(entry.get("missing") or ""),
        language=str(entry.get("language") or "ar"),
        asked_at=asked_at,
        route=dict(entry.get("route") or {}),
    )
    if pending.fresh(now or datetime.now(UTC)):
        return pending
    clear(scope)  # a question nobody answered is not an open question any more
    return None


def save(scope, pending: Pending, *, identity: Optional[dict[str, Any]] = None) -> None:
    """Write the open question atomically, readable only by this user."""
    path = _path(scope)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": VERSION,
        "identity": identity or {},
        "question": {
            "text": pending.question,
            "missing": pending.missing,
            "language": pending.language,
            "asked_at": pending.asked_at.isoformat(),
            "route": dict(pending.route),
            "intent": _intent_json(pending.intent),
        },
    }
    fd, temporary = tempfile.mkstemp(prefix=".awareness-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=1)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise


def clear(scope) -> None:
    """Drop the open question: it was answered, or he moved on."""
    with contextlib.suppress(FileNotFoundError, OSError):
        _path(scope).unlink()
