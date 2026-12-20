"""A menu a tool returned this turn, so the reply can be a poll instead of a typed list.

The download tool probes a source and returns its menu; the gateway used to render that menu as
text and wait for a typed number. The tool now leaves the menu here, and the reply path turns it
into a poll whose answer comes back as the number the tool expects.
"""

import threading
from typing import Any, Optional

_lock = threading.Lock()
_pending: dict[str, list] = {}


def set_pending(session_key: Optional[str], menu: list) -> None:
    """Remember this session's menu. Empty or unknown session: nothing to remember."""
    items = [item for item in (menu or []) if isinstance(item, dict)]
    if not session_key or not items:
        return
    with _lock:
        _pending[str(session_key)] = items


def peek_pending(session_key: Optional[str]) -> list:
    if not session_key:
        return []
    with _lock:
        return list(_pending.get(str(session_key)) or [])


def take_pending(session_key: Optional[str]) -> list:
    """The menu and forget it: one poll per menu."""
    if not session_key:
        return []
    with _lock:
        return list(_pending.pop(str(session_key), None) or [])


def clear() -> None:
    with _lock:
        _pending.clear()
