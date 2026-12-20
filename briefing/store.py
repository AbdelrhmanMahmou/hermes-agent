"""One identity's brief: its schedule, its sources, what it has learned, and what it sent.

The file lives in the speaker's own ``utility`` folder, beside their reminders, so the tick only ever
reads the settings of the person they belong to and sends to the chat that set them. A lock beside
the file keeps the gateway's tick and a tool call from writing it at the same moment - a brief sent
twice is worse than one sent a minute late.
"""

from __future__ import annotations

import json
import logging
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Optional

from utils.files import atomic_json_write

logger = logging.getLogger(__name__)

FILE_NAME = "brief.json"
LEGACY_FILE_NAME = "freegames.json"
VERSION = 1
LOG_DAYS = 7

_LOCKS: dict[str, threading.Lock] = {}
_GUARD = threading.Lock()

try:
    import fcntl
except ImportError:  # pragma: no cover - non-Unix
    fcntl = None


def _thread_lock(path: Path) -> threading.Lock:
    with _GUARD:
        lock = _LOCKS.get(str(path))
        if lock is None:
            lock = _LOCKS[str(path)] = threading.Lock()
        return lock


@contextmanager
def locked(path: Path) -> Iterator[None]:
    """One writer at a time, across threads and processes."""
    with _thread_lock(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(path.with_suffix(".lock"), "a+b")
        try:
            if fcntl is not None:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            handle.close()


def empty() -> dict[str, Any]:
    return {
        "version": VERSION,
        "identity": None,
        "schedule": None,
        "sources": ["free_games"],
        "interest": {},
        "history": {},
        "log": [],
    }


class BriefStore:
    """The brief settings for one identity's space."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    @classmethod
    def for_scope(cls, scope) -> BriefStore:
        """The store in a scope's own ``utility`` folder; raises ``ScopeRefusal`` for a blocked speaker."""
        return cls(scope.guard("utility") / FILE_NAME)

    @property
    def identity_key(self) -> str:
        """A stable name for this identity, taken from the space it owns."""
        return self.path.parent.parent.name

    def exists(self) -> bool:
        return self.path.is_file()

    def load(self) -> dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return empty()
        except (OSError, ValueError) as err:
            logger.warning("brief: unreadable store %s (%s); treating it as empty", self.path, err)
            return empty()
        if not isinstance(raw, dict):
            return empty()
        data = empty()
        for key in data:
            if key in raw:
                data[key] = raw[key]
        if not isinstance(data.get("schedule"), dict):
            data["schedule"] = None
        for key in ("interest", "history"):
            if not isinstance(data.get(key), dict):
                data[key] = {}
        if not isinstance(data.get("log"), list):
            data["log"] = []
        return data

    def save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_json_write(self.path, data, indent=1, mode=0o600, ensure_ascii=False)

    @contextmanager
    def edit(self) -> Iterator[dict[str, Any]]:
        with locked(self.path):
            data = self.load()
            yield data
            self.save(data)


def stores(root: Optional[Path] = None) -> list[BriefStore]:
    """Every identity that has a brief or a legacy free-games setting, in a stable order."""
    # The users root is per OS user, not per profile: it is the base ``gateway.user_scope`` gives
    # every identity, so it is the one place the stores of all identities are found.
    base = Path(root) if root is not None else Path.home() / ".hermes" / "users"  # health: allow HX001 -- per OS user, the base UserScope uses
    if not base.is_dir():
        return []
    found: dict[str, BriefStore] = {}
    for pattern in (f"*/utility/{FILE_NAME}", f"*/utility/{LEGACY_FILE_NAME}"):
        for path in sorted(base.glob(pattern)):
            found[str(path.parent)] = BriefStore(path.parent / FILE_NAME)
    return [found[key] for key in sorted(found)]


def legacy(store: BriefStore) -> Optional[dict[str, Any]]:
    """A free-games daily setting from before the brief existed, as a schedule this engine honours."""
    path = store.path.parent / LEGACY_FILE_NAME
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError):
        return None
    daily = raw.get("daily") if isinstance(raw, dict) else None
    if not isinstance(daily, dict) or not daily.get("enabled"):
        return None
    return {
        "enabled": True,
        "mode": "fixed",
        "time": daily.get("time"),
        "timezone": daily.get("timezone") or "UTC",
        "language": daily.get("language") or "ar",
        "route": daily.get("route") or {},
        "last_sent_day": daily.get("last_sent_day"),
        "attempts": int(daily.get("attempts") or 0),
        "sources": ["free_games"],
        "legacy": True,
    }


def stamp_legacy(store: BriefStore, day: str, moment: datetime) -> None:
    """Mark the old free-games setting as sent too, so its own tick can never send a second copy."""
    path = store.path.parent / LEGACY_FILE_NAME
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError):
        return
    daily = raw.get("daily") if isinstance(raw, dict) else None
    if not isinstance(daily, dict):
        return
    daily["last_sent_day"] = day
    daily["attempts"] = 0
    daily["last_sent_at"] = moment.isoformat()
    raw["daily"] = daily
    try:
        atomic_json_write(path, raw, indent=1, mode=0o600, ensure_ascii=False)
    except OSError as err:
        logger.warning("brief: could not stamp the legacy setting %s (%s)", path, err)


def history_from(log: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """How often each item has been sent, from the deliveries still on record."""
    history: dict[str, dict[str, int]] = {}
    for entry in log[-LOG_DAYS:]:
        for key in [row.get("key") for row in entry.get("items") or [] if isinstance(row, dict)]:
            record = history.setdefault(str(key), {"sent": 0, "passed": 0})
            record["sent"] += 1
    return history


def remember(data: dict[str, Any], items, moment: datetime, session_id: str = "") -> None:
    """Keep today's delivery on record: the next brief recognises what it already sent."""
    log = [entry for entry in data.get("log") or [] if isinstance(entry, dict)]
    log.append(
        {
            "at": moment.isoformat(),
            "day": moment.date().isoformat(),
            "session_id": session_id,
            "items": [
                {"key": item.key, "title": item.title, "source": item.source, "tags": list(item.tags)}
                for item in items
            ],
            "learned": False,
        }
    )
    data["log"] = log[-LOG_DAYS:]
    history = data.get("history") if isinstance(data.get("history"), dict) else {}
    for item in items:
        record = history.setdefault(item.key, {"sent": 0, "passed": 0})
        record["sent"] = int(record.get("sent") or 0) + 1
    data["history"] = history
