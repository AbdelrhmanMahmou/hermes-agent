"""One identity's reminders, in their own space, written atomically.

The file lives under the speaker's own ``utility`` folder (``gateway/user_scope.py``), so a guest's
reminders are theirs alone: no listing, cancel or fire path ever reads another identity's file.
Writes go through a temporary file and ``os.replace`` so a crash mid-write cannot leave a store
that a later read has to guess at.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import tempfile
import threading
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterator

logger = logging.getLogger(__name__)

FILE_NAME = "reminders.json"
VERSION = 1

PENDING, FIRED, CANCELLED, FAILED, EXPIRED = "pending", "fired", "cancelled", "failed", "expired"

# One process-wide lock per store path: the gateway's tick and a tool call can meet on the same file.
_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()

# A second, cross-process lock: a gateway and a desktop backend can both be ticking the same stores,
# and a reminder that fires twice is worse than one that fires a minute late.
try:
    import fcntl
except ImportError:  # pragma: no cover - non-Unix
    fcntl = None
try:
    import msvcrt
except ImportError:  # pragma: no cover - non-Windows
    msvcrt = None


def _lock_for(path: Path) -> threading.Lock:
    key = str(path)
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = _LOCKS[key] = threading.Lock()
        return lock


@contextlib.contextmanager
def _file_lock(path: Path):
    """Hold the store's lock file, so two processes cannot fire or rewrite the same store at once."""
    lock_path = path.with_suffix(".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_path, "a+b")
    try:
        if fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        elif msvcrt is not None:  # pragma: no cover - Windows
            if handle.seek(0, os.SEEK_END) == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        yield
    finally:
        try:
            if fcntl is not None:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            elif msvcrt is not None:  # pragma: no cover - Windows
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            handle.close()


def new_id() -> str:
    """A reminder id: short enough to read back in a chat, random enough never to collide."""
    return f"rmd_{uuid.uuid4().hex[:10]}"


def empty() -> dict[str, Any]:
    return {"version": VERSION, "identity": None, "timezone": None,
            "reminders": [], "prayer": None, "prayer_log": []}


def pending(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [record for record in data.get("reminders") or [] if record.get("status") == PENDING]


def due(data: dict[str, Any], now: datetime) -> list[dict[str, Any]]:
    """Pending reminders whose moment has come, oldest first."""
    ready = []
    for record in pending(data):
        try:
            at = datetime.fromisoformat(str(record.get("due_at")))
        except (TypeError, ValueError):
            logger.warning("reminder %s has an unreadable due_at; leaving it alone", record.get("id"))
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=UTC)
        if at <= now:
            ready.append(record)
    return sorted(ready, key=lambda record: str(record.get("due_at")))


def cancel(data: dict[str, Any], reminder_id: str) -> bool:
    """Mark this speaker's pending reminder cancelled; False when no such reminder is pending."""
    for record in data.get("reminders") or []:
        if record.get("id") == reminder_id and record.get("status") == PENDING:
            record["status"] = CANCELLED
            record["cancelled_at"] = datetime.now(UTC).isoformat()
            return True
    return False


class ReminderStore:
    """The reminders file for one identity's space."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    @classmethod
    def for_scope(cls, scope) -> ReminderStore:
        """The store in a scope's own ``utility`` folder; raises ``ScopeRefusal`` for a blocked speaker."""
        return cls(scope.guard("utility") / FILE_NAME)

    def exists(self) -> bool:
        return self.path.is_file()

    def load(self) -> dict[str, Any]:
        """The stored data, or an empty store when the file is absent or unreadable."""
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return empty()
        except (OSError, ValueError) as err:
            logger.warning("reminders: unreadable store %s (%s); treating it as empty", self.path, err)
            return empty()
        if not isinstance(raw, dict):
            return empty()
        data = empty()
        for key in data:
            if key in raw:
                data[key] = raw[key]
        data["reminders"] = [record for record in data.get("reminders") or [] if isinstance(record, dict)]
        data["prayer_log"] = [entry for entry in data.get("prayer_log") or [] if isinstance(entry, dict)]
        if not isinstance(data.get("prayer"), dict):
            data["prayer"] = None
        return data

    def save(self, data: dict[str, Any]) -> None:
        """Write the whole store atomically, readable only by this user."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(data, ensure_ascii=False, indent=1)
        fd, temporary = tempfile.mkstemp(prefix=".reminders-", suffix=".json", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temporary, 0o600)
            os.replace(temporary, self.path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(temporary)
            raise

    @contextmanager
    def locked(self) -> Iterator[None]:
        """Hold this store's locks for a read-modify-write that is not ``edit`` (the tick's pass)."""
        with _lock_for(self.path), _file_lock(self.path):
            yield

    @contextmanager
    def edit(self) -> Iterator[dict[str, Any]]:
        """Load, hand over the data, then save it - unless the block raised."""
        with _lock_for(self.path), _file_lock(self.path):
            data = self.load()
            yield data
            self.save(data)
