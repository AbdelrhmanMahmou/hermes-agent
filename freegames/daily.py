"""One identity's "send me the list every morning" setting, and the tick that delivers it.

The setting lives in the speaker's own ``utility`` folder, beside their reminders: the tick only
reads the stores it finds under each identity's own space and sends to the chat that set it, so one
person's morning list is never another's. Nothing here calls a model - the digest is the same
deterministic read the tool does, rendered at the moment it is sent so it is never yesterday's list.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable, Iterator, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from freegames.aggregate import Report, collect
from freegames.render import render_report
from utils.files import atomic_json_write

logger = logging.getLogger(__name__)

FILE_NAME = "freegames.json"
VERSION = 1
MAX_ATTEMPTS = 3

# One lock per store path in this process, and a lock file beside it for the other process: the
# gateway's tick and a tool call can meet on the same file, and a digest sent twice is worse than
# one sent a minute late.
_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()

try:
    import fcntl
except ImportError:  # pragma: no cover - non-Unix
    fcntl = None


def _thread_lock(path: Path) -> threading.Lock:
    with _LOCKS_GUARD:
        lock = _LOCKS.get(str(path))
        if lock is None:
            lock = _LOCKS[str(path)] = threading.Lock()
        return lock


@contextmanager
def _locked(path: Path) -> Iterator[None]:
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
    return {"version": VERSION, "identity": None, "daily": None}


def _zone(name: str):
    try:
        return ZoneInfo(name or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def parse_time(value: str) -> Optional[str]:
    """``HH:MM`` from what a person typed ("7", "7:05", "07:05", "7 pm"); None when it is not a time."""
    text = str(value or "").strip().lower().replace(" ", "")
    if not text:
        return None
    meridiem = ""
    for suffix in ("am", "pm", "ص", "م"):
        if text.endswith(suffix):
            meridiem, text = suffix, text[: -len(suffix)]
            break
    parts = text.split(":")
    if len(parts) > 2 or not parts[0].isdigit():
        return None
    hour = int(parts[0])
    minute = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
    if meridiem in ("pm", "م") and hour < 12:
        hour += 12
    if meridiem in ("am", "ص") and hour == 12:
        hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"


class DailyStore:
    """The free-games settings for one identity's space."""

    def __init__(self, path: str | Path):
        self.path = Path(path)

    @classmethod
    def for_scope(cls, scope) -> DailyStore:
        """The store in a scope's own ``utility`` folder; raises ``ScopeRefusal`` for a blocked speaker."""
        return cls(scope.guard("utility") / FILE_NAME)

    def exists(self) -> bool:
        return self.path.is_file()

    def load(self) -> dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return empty()
        except (OSError, ValueError) as err:
            logger.warning("free games: unreadable store %s (%s); treating it as empty", self.path, err)
            return empty()
        if not isinstance(raw, dict):
            return empty()
        data = empty()
        for key in data:
            if key in raw:
                data[key] = raw[key]
        if not isinstance(data.get("daily"), dict):
            data["daily"] = None
        return data

    def save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_json_write(self.path, data, indent=1, mode=0o600, ensure_ascii=False)

    @contextmanager
    def edit(self) -> Iterator[dict[str, Any]]:
        with _locked(self.path):
            data = self.load()
            yield data
            self.save(data)


def stores(root: Optional[Path] = None) -> list[DailyStore]:
    """Every identity's settings file under the users root, in a stable order."""
    # The users root is per OS user, not per profile: it is the base ``gateway.user_scope`` gives
    # every identity, so it is the one place the stores of all identities are found.
    base = Path(root) if root is not None else Path.home() / ".hermes" / "users"  # health: allow HX001 -- per OS user, the base UserScope uses
    if not base.is_dir():
        return []
    return [DailyStore(path) for path in sorted(base.glob(f"*/utility/{FILE_NAME}"))]


def due(data: dict[str, Any], now: datetime) -> bool:
    """Whether this identity's digest is owed right now: switched on, its time passed, not sent today."""
    daily = data.get("daily") or {}
    if not daily.get("enabled"):
        return False
    local = now.astimezone(_zone(str(daily.get("timezone") or "UTC")))
    at = parse_time(str(daily.get("time") or ""))
    if at is None:
        return False
    hour, minute = (int(part) for part in at.split(":"))
    if local.hour * 60 + local.minute < hour * 60 + minute:
        return False
    return str(daily.get("last_sent_day") or "") != local.date().isoformat()


def _deliver(route: dict[str, Any], text: str) -> tuple[bool, Optional[str]]:
    from reminders.delivery import deliver

    return deliver(route, text)


def tick(
    root: Optional[Path] = None,
    *,
    now: Optional[datetime] = None,
    collect_fn: Callable[[], Report] = collect,
    render_fn: Callable[..., str] = render_report,
    deliver_fn: Optional[Callable[[dict[str, Any], str], tuple[bool, Optional[str]]]] = None,
) -> list[dict[str, Any]]:
    """Send every identity whose morning list is due; one read of the sources serves them all."""
    moment = now or datetime.now(UTC)
    outcomes: list[dict[str, Any]] = []
    report: Optional[Report] = None
    for store in stores(root):
        with _locked(store.path):
            data = store.load()
            if not due(data, moment):
                continue
            daily = data.get("daily") or {}
            if report is None:
                try:
                    report = collect_fn()
                except Exception:  # every source failing is still an answer he must hear
                    logger.warning("free games: digest could not be built", exc_info=True)
                    report = Report(offers=(), sources=(), discounts=(), generated_at=moment)
            text = render_fn(
                report,
                language=str(daily.get("language") or "ar"),
                zone=str(daily.get("timezone") or "UTC"),
                now=moment,
            )
            delivered, error = (deliver_fn or _deliver)(dict(daily.get("route") or {}), text)
            local = moment.astimezone(_zone(str(daily.get("timezone") or "UTC")))
            attempts = int(daily.get("attempts") or 0) + 1
            daily["attempts"] = attempts
            daily["last_error"] = error
            if delivered or attempts >= MAX_ATTEMPTS:
                daily["last_sent_day"] = local.date().isoformat()
                daily["attempts"] = 0
                daily["last_sent_at"] = moment.isoformat()
            data["daily"] = daily
            store.save(data)
            outcomes.append(
                {"path": str(store.path), "delivered": delivered, "error": error, "text": text}
            )
    return outcomes


def tick_safely() -> list[dict[str, Any]]:
    """The gateway chore's entry point: never let one identity's failure stop the others."""
    try:
        return tick()
    except Exception:
        logger.warning("free games digest tick failed", exc_info=True)
        return []
