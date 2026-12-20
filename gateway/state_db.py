"""The state database this deployment already writes, opened for a read or a small append.

Upstream keeps its session store behind ``persistence``; the tracing and event-log modules
only need a connection to the same file, so the path is derived once here from the active
Hermes home rather than reaching into the store's internals.
"""

from __future__ import annotations

import sqlite3

from hermes_cli.sqlite_safe_read import connect_tracked
from pathlib import Path
from typing import Optional


def state_db_path(explicit_home: Optional[Path] = None) -> Path:
    if explicit_home is not None:
        return Path(explicit_home) / "state.db"
    from hermes_constants import get_hermes_home

    return Path(get_hermes_home()) / "state.db"


def connect_state_db(explicit_home: Optional[Path] = None) -> sqlite3.Connection:
    path = state_db_path(explicit_home)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Tracked, so a byte probe of state.db sees this connection's fd instead of cancelling its locks.
    return connect_tracked(path, tracking_path=path, timeout=5.0)
